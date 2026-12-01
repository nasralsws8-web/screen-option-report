"""Select an option contract for a Stage1Signal via hard gates only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Union

from .gates import (
    FAIL_COMPLIANCE_NOT_PASS,
    FAIL_NO_CANDIDATES,
    FAIL_RIGHT_MISMATCH,
    FAIL_SIGNAL_NOT_ACTIONABLE,
    FAIL_SYMBOL_MISMATCH,
    evaluate_candidate,
    parse_asof_date,
)
from .models import (
    GateLimits,
    OptionCandidate,
    Stage1Signal,
    Stage2Contract,
    Stage2ContractResult,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def expected_right(signal: Stage1Signal) -> Optional[str]:
    if signal.signal == "long":
        return "call"
    if signal.signal == "short":
        return "put"
    return None


def validate_signal(signal: Stage1Signal) -> Optional[str]:
    if signal.compliance_status != "pass":
        return FAIL_COMPLIANCE_NOT_PASS
    if signal.signal not in ("long", "short"):
        return FAIL_SIGNAL_NOT_ACTIONABLE
    return None


def _preference_key(candidate: OptionCandidate, limits: GateLimits) -> tuple:
    """Lower is better among gate-passing candidates (not compensatory scoring)."""
    target = (limits.prem_min + limits.prem_max) / 2.0
    sp = abs(candidate.ask - candidate.bid)
    return (abs(candidate.premium - target), sp, -float(candidate.open_interest or 0))


def select_contract(
    signal: Union[Stage1Signal, dict],
    candidates: Sequence[Union[OptionCandidate, dict]],
    limits: Optional[GateLimits] = None,
) -> Stage2ContractResult:
    """Pick the first preference-ordered candidate that passes every hard gate.

    Any failed gate rejects that candidate with that fail_reason. No score
    blends across gates. If every candidate fails, return the fail_reason of
    the preferred candidate (lowest preference key).
    """
    if not isinstance(signal, Stage1Signal):
        signal = Stage1Signal.from_dict(signal)
    limits = limits or GateLimits()

    signal_fail = validate_signal(signal)
    if signal_fail is not None:
        return Stage2ContractResult.fail_result(signal, signal_fail)

    want_right = expected_right(signal)
    assert want_right is not None

    parsed: List[OptionCandidate] = []
    for raw in candidates:
        cand = raw if isinstance(raw, OptionCandidate) else OptionCandidate.from_dict(raw)
        if cand.underlying.upper() != signal.symbol.upper():
            continue
        if cand.right != want_right:
            continue
        parsed.append(cand)

    if not parsed and list(candidates):
        # Candidates existed but none matched symbol/right.
        sample = (
            candidates[0]
            if isinstance(candidates[0], OptionCandidate)
            else OptionCandidate.from_dict(candidates[0])
        )
        if sample.underlying.upper() != signal.symbol.upper():
            return Stage2ContractResult.fail_result(signal, FAIL_SYMBOL_MISMATCH)
        return Stage2ContractResult.fail_result(signal, FAIL_RIGHT_MISMATCH)

    if not parsed:
        return Stage2ContractResult.fail_result(signal, FAIL_NO_CANDIDATES)

    asof = parse_asof_date(signal.signal_time)
    ordered = sorted(parsed, key=lambda c: _preference_key(c, limits))

    first_fail_reason: Optional[str] = None
    for cand in ordered:
        ok, reason = evaluate_candidate(cand, limits, asof)
        if ok:
            return Stage2ContractResult.pass_result(
                signal, Stage2Contract.from_candidate(cand)
            )
        if first_fail_reason is None:
            first_fail_reason = reason

    return Stage2ContractResult.fail_result(
        signal, first_fail_reason or FAIL_NO_CANDIDATES
    )


def load_json(path: Union[str, Path]) -> object:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_stage1_fixtures(
    path: Optional[Union[str, Path]] = None,
) -> List[Stage1Signal]:
    path = Path(path) if path else FIXTURES_DIR / "stage1_signals.json"
    data = load_json(path)
    if not isinstance(data, list):
        raise ValueError("stage1 fixtures must be a JSON list")
    return [Stage1Signal.from_dict(row) for row in data]


def load_candidate_fixtures(
    path: Optional[Union[str, Path]] = None,
) -> List[OptionCandidate]:
    path = Path(path) if path else FIXTURES_DIR / "option_candidates.json"
    data = load_json(path)
    if not isinstance(data, list):
        raise ValueError("candidate fixtures must be a JSON list")
    return [OptionCandidate.from_dict(row) for row in data]


def run_fixtures(
    signals: Optional[Iterable[Stage1Signal]] = None,
    candidates: Optional[Sequence[OptionCandidate]] = None,
    limits: Optional[GateLimits] = None,
) -> List[Stage2ContractResult]:
    """Evaluate fixture Stage1 signals against fixture option candidates."""
    signals = list(signals) if signals is not None else load_stage1_fixtures()
    candidates = list(candidates) if candidates is not None else load_candidate_fixtures()
    limits = limits or GateLimits()
    return [select_contract(sig, candidates, limits=limits) for sig in signals]


def results_to_jsonl(results: Sequence[Stage2ContractResult]) -> str:
    return "\n".join(json.dumps(r.to_dict(), ensure_ascii=False) for r in results) + "\n"


if __name__ == "__main__":
    out = run_fixtures()
    print(results_to_jsonl(out), end="")
