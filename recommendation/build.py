"""Build Stage3Recommendation from Stage1Signal + Stage2ContractResult."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union

from contract.models import GateLimits, Stage1Signal, Stage2ContractResult
from contract.select import load_candidate_fixtures, select_contract

from .grade import contract_quality_grade, final_grade
from .models import Stage3Recommendation
from .plan import (
    PlanLimits,
    PlanRejected,
    build_stock_plan,
    inspect_stock_levels,
)
from .sharia import inactive_reason, trading_is_active

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class RecommendationError(ValueError):
    """Input rejected before a Stage3Recommendation can be built."""


def _as_signal(signal: Union[Stage1Signal, Mapping[str, Any]]) -> Stage1Signal:
    if isinstance(signal, Stage1Signal):
        return signal
    return Stage1Signal.from_dict(signal)


def _as_result(
    result: Union[Stage2ContractResult, Mapping[str, Any]],
) -> Stage2ContractResult:
    if isinstance(result, Stage2ContractResult):
        return result
    data = dict(result)
    contract_raw = data.get("contract")
    contract = None
    if contract_raw is not None:
        from contract.models import Stage2Contract

        contract = Stage2Contract(
            underlying=str(contract_raw["underlying"]).upper(),
            option_symbol=str(contract_raw["option_symbol"]),
            right=str(contract_raw["right"]).lower(),
            strike=float(contract_raw["strike"]),
            expiry=str(contract_raw["expiry"])[:10],
            premium=float(contract_raw["premium"]),
            bid=float(contract_raw["bid"]),
            ask=float(contract_raw["ask"]),
            spread=float(contract_raw["spread"]),
            volume=(
                None
                if contract_raw.get("volume") is None
                else float(contract_raw["volume"])
            ),
            open_interest=(
                None
                if contract_raw.get("open_interest") is None
                else float(contract_raw["open_interest"])
            ),
        )
    return Stage2ContractResult(
        signal_id=str(data["signal_id"]),
        symbol=str(data["symbol"]).upper(),
        passed=bool(data["passed"]),
        fail_reason=(
            None if data.get("fail_reason") is None else str(data["fail_reason"])
        ),
        contract=contract,
    )


def _opt_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def extract_stock_levels(
    signal: Union[Stage1Signal, Mapping[str, Any]],
) -> dict[str, Optional[float]]:
    """Pull spot / stock_stop / vwap without inventing Stage1 schema fields.

    Reads optional keys from a raw mapping when present (Stage1 PR will add
    them to the typed model). ``stock_stop`` defaults to ``vwap`` at plan time.
    """
    if isinstance(signal, Mapping):
        raw = signal
        typed = Stage1Signal.from_dict(signal)
    else:
        typed = signal
        raw = {}

    spot = _opt_float(
        raw.get("spot", raw.get("price", raw.get("underlying_price")))
    )
    if spot is None:
        spot = _opt_float(getattr(typed, "spot", None))
    stock_stop = _opt_float(raw.get("stock_stop", raw.get("stop_stock")))
    if stock_stop is None:
        stock_stop = _opt_float(getattr(typed, "stock_stop", None))
    vwap = _opt_float(raw.get("vwap"))
    if vwap is None:
        vwap = typed.vwap
    return {"spot": spot, "stock_stop": stock_stop, "vwap": vwap}


def build_recommendation(
    signal: Union[Stage1Signal, Mapping[str, Any]],
    result: Union[Stage2ContractResult, Mapping[str, Any]],
    *,
    plan_limits: Optional[PlanLimits] = None,
    gate_limits: Optional[GateLimits] = None,
) -> Stage3Recommendation:
    """Consume Stage1 + matching passed Stage2 → Stage3Recommendation.

    Entry = option ask. Stop/targets/R:R are **stock** levels (no premium
    conversion / no delta). Requires ``spot``; rejects legacy signals without it.
    """
    levels = extract_stock_levels(signal)
    if levels["spot"] is None:
        raise RecommendationError(
            "reject: missing spot (legacy Stage1Signal without underlying "
            "price at signal_time)"
        )
    gap = inspect_stock_levels(**levels)
    if gap.missing:
        raise RecommendationError(gap.message())

    sig = _as_signal(signal)
    res = _as_result(result)
    gates = gate_limits or GateLimits()

    if sig.signal_id != res.signal_id:
        raise RecommendationError(
            f"signal_id mismatch: signal={sig.signal_id!r} result={res.signal_id!r}"
        )
    if sig.symbol.upper() != res.symbol.upper():
        raise RecommendationError(
            f"symbol mismatch: signal={sig.symbol!r} result={res.symbol!r}"
        )
    if not res.passed or res.contract is None:
        raise RecommendationError(
            f"Stage2ContractResult did not pass: {res.fail_reason!r}"
        )
    if sig.compliance_status != "pass":
        raise RecommendationError(
            f"compliance_status must be pass, got {sig.compliance_status!r}"
        )
    if sig.signal not in ("long", "short"):
        raise RecommendationError(f"signal not actionable: {sig.signal!r}")
    if sig.strength == "none":
        raise RecommendationError("signal strength 'none' cannot be graded")

    contract = res.contract
    # final_grade = weaker(signal strength, contract quality) only.
    # reward_risk / stop_distance_pct are exit-plan numbers — not quality inputs.
    quality = contract_quality_grade(contract, gates)
    grade = final_grade(sig.strength, quality)

    try:
        plan = build_stock_plan(
            ask=contract.ask,
            spot=float(levels["spot"]),  # type: ignore[arg-type]
            vwap=float(levels["vwap"]),  # type: ignore[arg-type]
            side=sig.signal,
            stock_stop=(
                None
                if levels["stock_stop"] is None
                else float(levels["stock_stop"])
            ),
            limits=plan_limits,
        )
    except PlanRejected as exc:
        raise RecommendationError(str(exc)) from exc

    active = trading_is_active()
    reason = inactive_reason()

    return Stage3Recommendation(
        signal_id=sig.signal_id,
        symbol=sig.symbol,
        option_symbol=contract.option_symbol,
        right=contract.right,
        strike=float(contract.strike),
        expiry=contract.expiry,
        entry=plan.entry,
        stop_loss=plan.stop_loss,
        targets=plan.targets,
        stop_distance_pct=plan.stop_distance_pct,
        reward_risk=plan.primary_reward_risk,
        reward_risk_targets=plan.reward_risk,
        final_grade=grade,
        signal_strength=str(sig.strength).upper(),
        contract_quality=quality,
        trading_active=active,
        inactive_reason=reason,
        premium=float(contract.premium),
        bid=float(contract.bid),
        ask=float(contract.ask),
        signal=sig.signal,
        signal_time=sig.signal_time,
    )


def load_stage1_level_fixtures(
    path: Optional[Union[str, Path]] = None,
) -> list[dict[str, Any]]:
    """Stage1-shaped dicts that include spot / vwap / stock_stop for Stage3 tests."""
    path = Path(path) if path else FIXTURES_DIR / "stage1_with_levels.json"
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError("stage1_with_levels fixtures must be a JSON list")
    return list(data)


def run_fixtures(
    *,
    plan_limits: Optional[PlanLimits] = None,
    gate_limits: Optional[GateLimits] = None,
) -> list[Stage3Recommendation]:
    """Build recommendations from recommendation fixtures that carry stock levels."""
    signals = load_stage1_level_fixtures()
    candidates = load_candidate_fixtures()
    out: list[Stage3Recommendation] = []
    for raw in signals:
        sig = Stage1Signal.from_dict(raw)
        result = select_contract(sig, candidates)
        if not result.passed:
            continue
        try:
            out.append(
                build_recommendation(
                    raw, result, plan_limits=plan_limits, gate_limits=gate_limits
                )
            )
        except RecommendationError:
            continue
    return out


def results_to_jsonl(rows: Sequence[Stage3Recommendation]) -> str:
    return "\n".join(json.dumps(r.to_dict(), ensure_ascii=False) for r in rows) + "\n"


def write_fixture_snapshot(path: Optional[Union[str, Path]] = None) -> Path:
    """Write JSONL of fixture recommendations under recommendation/fixtures/."""
    dest = Path(path) if path else FIXTURES_DIR / "stage3_recommendations.jsonl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(results_to_jsonl(run_fixtures()), encoding="utf-8")
    return dest
