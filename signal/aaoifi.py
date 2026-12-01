"""
AAOIFI-inspired Shariah compliance screen for Stage 1.

Order (strict):
  1) Business activity screen
  2) Dated financial ratios (as_of <= evaluation time)
  3) compliance status: pass | fail | pending (disputed / incomplete → pending)

Pure functions — callers inject activity + ratios. No live API required for tests.
Optional secret-backed fetchers may read `.env` only (never hard-code keys).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any


class ComplianceStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    PENDING = "pending"


# Activity buckets. Disputed industries stay pending for human review.
FAIL_ACTIVITIES = frozenset(
    {
        "alcohol",
        "pork",
        "gambling",
        "casino",
        "adult_entertainment",
        "conventional_banking",
        "conventional_insurance",
        "interest_based_lending",
        "tobacco",
        "cannabis",
    }
)

# Not automatically fail or pass — require review.
DISPUTED_ACTIVITIES = frozenset(
    {
        "weapons",
        "defense",
        "media_entertainment",
        "hotels",
        "airlines",
        "mixed_financials",
        "fintech_lending",
    }
)

# AAOIFI Shari'ah Standard No. 21 (Financial Papers — Shares and Bonds), §3/4.
# Ceilings are fractions (not percent). See signal/AAOIFI_RATIOS.md.
MAX_DEBT_TO_MARKET_CAP = 0.30  # §3/4/2 interest-bearing debt / market cap
MAX_INTEREST_BEARING_TO_MARKET_CAP = 0.30  # §3/4/3 interest-taking deposits / market cap
MAX_IMPERMISSIBLE_INCOME_RATIO = 0.05  # §3/4/4 prohibited income / total income


@dataclass(frozen=True)
class ActivityInput:
    """Business activity facts known at evaluation time."""

    symbol: str
    sector: str = ""
    industry: str = ""
    activities: tuple[str, ...] = ()
    notes: str = ""


@dataclass(frozen=True)
class FinancialRatios:
    """
    Point-in-time fundamentals. `as_of` must be on or before evaluation date
    (no look-ahead). Missing fields → pending, not silent pass.
    """

    as_of: date
    market_cap: float | None = None
    total_debt: float | None = None
    interest_bearing_securities: float | None = None
    impermissible_income: float | None = None
    total_revenue: float | None = None
    source: str = "provided"


@dataclass(frozen=True)
class ComplianceResult:
    status: ComplianceStatus
    reason: str
    activity_status: ComplianceStatus
    ratios_status: ComplianceStatus | None
    metrics: dict[str, Any]

    def as_contract_fields(self) -> dict[str, str]:
        out = {"compliance_status": self.status.value}
        if self.status is not ComplianceStatus.PASS:
            out["compliance_reason"] = self.reason
        return out


def _norm_token(s: str) -> str:
    return (s or "").strip().lower().replace(" ", "_").replace("-", "_")


def _activity_tokens(activity: ActivityInput) -> set[str]:
    tokens = {_norm_token(a) for a in activity.activities if a}
    tokens.add(_norm_token(activity.sector))
    tokens.add(_norm_token(activity.industry))
    tokens.discard("")
    # Loose keyword hits from free-text industry/sector.
    blob = " ".join(
        [
            activity.sector or "",
            activity.industry or "",
            " ".join(activity.activities),
            activity.notes or "",
        ]
    ).lower()
    for key in FAIL_ACTIVITIES | DISPUTED_ACTIVITIES:
        if key.replace("_", " ") in blob or key in blob.replace(" ", "_"):
            tokens.add(key)
    # Extra plain-language aliases.
    aliases = {
        "bank": "conventional_banking",
        "banks": "conventional_banking",
        "insurance": "conventional_insurance",
        "beer": "alcohol",
        "wine": "alcohol",
        "liquor": "alcohol",
        "casino": "gambling",
        "gaming": "gambling",
        "cigarette": "tobacco",
        "defense": "defense",
        "aerospace_defense": "defense",
    }
    for needle, mapped in aliases.items():
        if needle in blob:
            tokens.add(mapped)
    return tokens


def screen_activity(activity: ActivityInput) -> tuple[ComplianceStatus, str]:
    tokens = _activity_tokens(activity)
    hits_fail = sorted(tokens & FAIL_ACTIVITIES)
    if hits_fail:
        return (
            ComplianceStatus.FAIL,
            f"activity_fail:{','.join(hits_fail)}",
        )
    hits_disputed = sorted(tokens & DISPUTED_ACTIVITIES)
    if hits_disputed:
        return (
            ComplianceStatus.PENDING,
            f"activity_disputed:{','.join(hits_disputed)}",
        )
    if not tokens and not (activity.sector or activity.industry or activity.activities):
        return ComplianceStatus.PENDING, "activity_unknown"
    return ComplianceStatus.PASS, "activity_pass"


def _eval_date(as_of_time: datetime | date) -> date:
    if isinstance(as_of_time, datetime):
        return as_of_time.date()
    return as_of_time


def screen_ratios(
    ratios: FinancialRatios | None,
    *,
    evaluation_time: datetime | date,
) -> tuple[ComplianceStatus, str, dict[str, Any]]:
    """Dated ratio screen. Future as_of relative to evaluation_time → pending (reject look-ahead)."""
    metrics: dict[str, Any] = {}
    if ratios is None:
        return ComplianceStatus.PENDING, "ratios_missing", metrics

    eval_d = _eval_date(evaluation_time)
    if ratios.as_of > eval_d:
        return (
            ComplianceStatus.PENDING,
            f"ratios_lookahead:as_of={ratios.as_of.isoformat()}>eval={eval_d.isoformat()}",
            metrics,
        )

    required = {
        "market_cap": ratios.market_cap,
        "total_debt": ratios.total_debt,
        "interest_bearing_securities": ratios.interest_bearing_securities,
        "impermissible_income": ratios.impermissible_income,
        "total_revenue": ratios.total_revenue,
    }
    missing = [k for k, v in required.items() if v is None]
    if missing:
        return (
            ComplianceStatus.PENDING,
            f"ratios_incomplete:{','.join(missing)}",
            metrics,
        )

    mcap = float(ratios.market_cap or 0.0)
    revenue = float(ratios.total_revenue or 0.0)
    if mcap <= 0 or revenue <= 0:
        return ComplianceStatus.PENDING, "ratios_non_positive_base", metrics

    debt_ratio = float(ratios.total_debt) / mcap
    interest_ratio = float(ratios.interest_bearing_securities) / mcap
    impure_ratio = float(ratios.impermissible_income) / revenue
    metrics.update(
        {
            "as_of": ratios.as_of.isoformat(),
            "debt_to_market_cap": round(debt_ratio, 6),
            "interest_bearing_to_market_cap": round(interest_ratio, 6),
            "impermissible_income_ratio": round(impure_ratio, 6),
            "source": ratios.source,
        }
    )

    fails: list[str] = []
    if debt_ratio > MAX_DEBT_TO_MARKET_CAP:
        fails.append(
            f"debt_to_market_cap>{MAX_DEBT_TO_MARKET_CAP:.2f}({debt_ratio:.4f})"
        )
    if interest_ratio > MAX_INTEREST_BEARING_TO_MARKET_CAP:
        fails.append(
            f"interest_bearing_to_market_cap>{MAX_INTEREST_BEARING_TO_MARKET_CAP:.2f}({interest_ratio:.4f})"
        )
    if impure_ratio > MAX_IMPERMISSIBLE_INCOME_RATIO:
        fails.append(
            f"impermissible_income_ratio>{MAX_IMPERMISSIBLE_INCOME_RATIO:.2f}({impure_ratio:.4f})"
        )
    if fails:
        return ComplianceStatus.FAIL, "ratios_fail:" + ";".join(fails), metrics
    return ComplianceStatus.PASS, "ratios_pass", metrics


def screen_compliance(
    activity: ActivityInput,
    ratios: FinancialRatios | None,
    *,
    evaluation_time: datetime | date,
) -> ComplianceResult:
    """Full AAOIFI-ordered screen. Disputed/incomplete → pending."""
    act_status, act_reason = screen_activity(activity)
    if act_status is ComplianceStatus.FAIL:
        return ComplianceResult(
            status=ComplianceStatus.FAIL,
            reason=act_reason,
            activity_status=act_status,
            ratios_status=None,
            metrics={},
        )
    if act_status is ComplianceStatus.PENDING:
        return ComplianceResult(
            status=ComplianceStatus.PENDING,
            reason=act_reason,
            activity_status=act_status,
            ratios_status=None,
            metrics={},
        )

    ratio_status, ratio_reason, metrics = screen_ratios(
        ratios, evaluation_time=evaluation_time
    )
    if ratio_status is ComplianceStatus.PASS:
        return ComplianceResult(
            status=ComplianceStatus.PASS,
            reason="compliance_pass",
            activity_status=act_status,
            ratios_status=ratio_status,
            metrics=metrics,
        )
    return ComplianceResult(
        status=ratio_status,
        reason=ratio_reason,
        activity_status=act_status,
        ratios_status=ratio_status,
        metrics=metrics,
    )
