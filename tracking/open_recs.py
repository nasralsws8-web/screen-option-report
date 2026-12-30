"""Symbols that already have an open Stage 4 recommendation.

Open means a tracking row whose outcome is still ``open``. Direction is
ignored: one open long or short blocks any new recommendation on that symbol.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tracking.log import load_rows
from tracking.rows import OPEN_OUTCOME


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path or not Path(path).exists():
        return []
    rows: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            rows.append(json.loads(text))
    return rows


def _latest_recommendations_by_signal_id(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in _load_jsonl(path):
        sid = str(row.get("signal_id") or "").strip()
        if sid:
            out[sid] = row
    return out


def open_recommendation_symbols(
    tracking_path: Path,
    recommendation_path: Path,
) -> set[str]:
    """Return symbols with at least one open Stage 4 row, either direction."""
    recs = _latest_recommendations_by_signal_id(Path(recommendation_path))
    symbols: set[str] = set()
    for row in load_rows(str(tracking_path)):
        if str(row.get("outcome") or "") != OPEN_OUTCOME:
            continue
        sid = str(row.get("signal_id") or "")
        rec = recs.get(sid) or {}
        sym = str(rec.get("symbol") or sid.split(":", 1)[0]).upper().strip()
        if sym:
            symbols.add(sym)
    return symbols
