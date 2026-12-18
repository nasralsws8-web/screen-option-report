"""
SPUS holdings list — live Stage 1 provisional compliance gate.

On-list → provisional pass (not a full AAOIFI ratio substitute).
Off-list → fail with ``not_in_SPUS_list``.
Download failure or CSV Date older than 35 calendar days → every symbol
``pending`` with ``list_unavailable`` / ``list_stale`` (never mark compliant).

No paid API. Issuer free CSVs only.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

LIST_SOURCE = "SPUS"
PROVISIONAL_PASS_REASON = "متوافق مبدئياً حسب SPUS"
REASON_NOT_IN_LIST = "not_in_SPUS_list"
REASON_LIST_UNAVAILABLE = "list_unavailable"
REASON_LIST_STALE = "list_stale"

PRIMARY_URL = (
    "https://www.sp-funds.com/wp-content/uploads/data/TidalFG_Holdings_SPUS.csv"
)
FALLBACK_URL = (
    "https://www.sp-funds.com/data/TidalETF_Services.40ZZ.UP_Holdings_SPUS.csv"
)

MAX_LIST_AGE_DAYS = 35
MIN_EQUITY_TICKERS = 100
DEFAULT_ARCHIVE_DIR = Path(__file__).resolve().parent / "spus_lists"

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.]{0,9}$")


@dataclass(frozen=True)
class SpusListSnapshot:
    """Parsed holdings snapshot used by the live Stage 1 gate."""

    as_of_date: Optional[date]
    tickers: frozenset[str]
    source_url: str
    fetched_at: datetime
    raw_csv: str
    status: str  # ok | unavailable | stale
    reason: Optional[str]

    @property
    def list_source(self) -> str:
        return LIST_SOURCE

    def membership(self, symbol: str) -> tuple[str, str]:
        """
        Return (compliance_status, compliance_reason_or_provisional_note).

        When the list is unavailable/stale every symbol is pending.
        """
        sym = symbol.upper().strip()
        if self.status == "unavailable":
            return "pending", REASON_LIST_UNAVAILABLE
        if self.status == "stale":
            return "pending", REASON_LIST_STALE
        if sym in self.tickers:
            return "pass", PROVISIONAL_PASS_REASON
        return "fail", REASON_NOT_IN_LIST


def parse_list_date(raw: str) -> Optional[date]:
    text = (raw or "").strip()
    if not text:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _normalize_ticker(raw: str) -> Optional[str]:
    sym = (raw or "").strip().upper()
    if not sym or sym in {"CASH", "USD", "N/A", "-"}:
        return None
    # Drop CVR / money-market noise and CUSIP-like tokens.
    if "CVR" in sym or len(sym) > 10:
        return None
    if not _TICKER_RE.match(sym):
        return None
    return sym


def parse_spus_csv(text: str) -> tuple[Optional[date], frozenset[str]]:
    """Parse issuer CSV → (as_of_date, equity tickers)."""
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("SPUS CSV missing header")
    fields = {name.strip(): name for name in reader.fieldnames if name}
    date_col = fields.get("Date")
    ticker_col = fields.get("StockTicker")
    if not date_col or not ticker_col:
        raise ValueError("SPUS CSV missing Date or StockTicker column")

    as_of: Optional[date] = None
    tickers: set[str] = set()
    for row in reader:
        if as_of is None:
            as_of = parse_list_date(row.get(date_col, ""))
        sym = _normalize_ticker(row.get(ticker_col, ""))
        if sym:
            tickers.add(sym)
    return as_of, frozenset(tickers)


def _http_get(url: str, timeout: float = 30.0) -> str:
    req = Request(url, headers={"User-Agent": _USER_AGENT})
    with urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return raw.decode("utf-8-sig", errors="replace")


def download_spus_csv(
    *,
    primary_url: str = PRIMARY_URL,
    fallback_url: str = FALLBACK_URL,
    timeout: float = 30.0,
) -> tuple[str, str]:
    """Return (csv_text, source_url). Tries primary then fallback."""
    errors: list[str] = []
    for url in (primary_url, fallback_url):
        try:
            return _http_get(url, timeout=timeout), url
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            errors.append(f"{url}: {exc}")
    raise RuntimeError("SPUS download failed: " + "; ".join(errors))


def archive_spus_csv(
    text: str,
    as_of: date,
    archive_dir: Path | None = None,
) -> Path:
    """Write ``SPUS_YYYY-MM-DD.csv`` under signal/spus_lists/."""
    folder = Path(archive_dir) if archive_dir else DEFAULT_ARCHIVE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"SPUS_{as_of.isoformat()}.csv"
    path.write_text(text, encoding="utf-8")
    return path


def evaluate_freshness(
    as_of: Optional[date],
    *,
    today: Optional[date] = None,
    max_age_days: int = MAX_LIST_AGE_DAYS,
) -> tuple[str, Optional[str]]:
    """Return (status, reason) where status is ok|stale|unavailable."""
    if as_of is None:
        return "unavailable", REASON_LIST_UNAVAILABLE
    ref = today or datetime.now(timezone.utc).date()
    age = (ref - as_of).days
    if age < 0:
        # Future date in file — treat as unusable.
        return "unavailable", REASON_LIST_UNAVAILABLE
    if age > max_age_days:
        return "stale", REASON_LIST_STALE
    return "ok", None


def load_spus_snapshot(
    *,
    today: Optional[date] = None,
    archive_dir: Path | None = None,
    primary_url: str = PRIMARY_URL,
    fallback_url: str = FALLBACK_URL,
    csv_text: Optional[str] = None,
    source_url: str = "injected",
    fetch: bool = True,
    max_age_days: int = MAX_LIST_AGE_DAYS,
    min_equity_tickers: int = MIN_EQUITY_TICKERS,
    timeout: float = 30.0,
) -> SpusListSnapshot:
    """
    Download (or accept injected CSV), parse, archive on success, evaluate age.

    When download/parse fails → status unavailable (no ticker is compliant).
    """
    fetched_at = datetime.now(timezone.utc)
    ref_today = today or fetched_at.date()

    if csv_text is None:
        if not fetch:
            return SpusListSnapshot(
                as_of_date=None,
                tickers=frozenset(),
                source_url=source_url,
                fetched_at=fetched_at,
                raw_csv="",
                status="unavailable",
                reason=REASON_LIST_UNAVAILABLE,
            )
        try:
            csv_text, source_url = download_spus_csv(
                primary_url=primary_url,
                fallback_url=fallback_url,
                timeout=timeout,
            )
        except Exception:
            return SpusListSnapshot(
                as_of_date=None,
                tickers=frozenset(),
                source_url=source_url,
                fetched_at=fetched_at,
                raw_csv="",
                status="unavailable",
                reason=REASON_LIST_UNAVAILABLE,
            )

    try:
        as_of, tickers = parse_spus_csv(csv_text)
    except Exception:
        return SpusListSnapshot(
            as_of_date=None,
            tickers=frozenset(),
            source_url=source_url,
            fetched_at=fetched_at,
            raw_csv=csv_text or "",
            status="unavailable",
            reason=REASON_LIST_UNAVAILABLE,
        )

    status, reason = evaluate_freshness(
        as_of, today=ref_today, max_age_days=max_age_days
    )
    # Sparse/broken download → unavailable (all pending), not mass reject.
    if status == "ok" and len(tickers) < int(min_equity_tickers):
        status = "unavailable"
        reason = REASON_LIST_UNAVAILABLE
        tickers = frozenset()

    if status == "ok" and as_of is not None:
        try:
            archive_spus_csv(csv_text, as_of, archive_dir=archive_dir)
        except OSError:
            # Archive failure must not invent compliance; keep ok membership
            # if parse+freshness already succeeded.
            pass

    return SpusListSnapshot(
        as_of_date=as_of,
        tickers=tickers,
        source_url=source_url,
        fetched_at=fetched_at,
        raw_csv=csv_text,
        status=status,
        reason=reason,
    )


def list_as_of_iso(snapshot: SpusListSnapshot) -> Optional[str]:
    if snapshot.as_of_date is None:
        return None
    return snapshot.as_of_date.isoformat()


def attach_list_metadata(signal: dict, snapshot: SpusListSnapshot) -> dict:
    """Stamp list_source + list_as_of_date on every Stage1 signal."""
    out = dict(signal)
    out["list_source"] = LIST_SOURCE
    as_of = list_as_of_iso(snapshot)
    if as_of is not None:
        out["list_as_of_date"] = as_of
    else:
        out["list_as_of_date"] = None
    return out
