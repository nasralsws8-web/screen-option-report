"""Stage3Recommendation shape matching docs/stage-data-contract.md Stage 3."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple


GRADE_VALUES = frozenset({"A", "B", "C", "D"})
# Stage-2-passed contracts only — never D.
CONTRACT_QUALITY_VALUES = frozenset({"A", "B", "C"})


@dataclass(frozen=True)
class Stage3Recommendation:
    """Stage 3 output: numbers-only recommendation for a passed Stage 2 contract.

    Units:
    - ``entry``: option ask (USD premium per share)
    - ``stop_loss`` / ``targets``: **stock** USD levels (exit when stock hits them)
    - ``stop_distance_pct``: ``|spot − VWAP| / spot`` (fraction; surface clearly)
    - ``reward_risk``: exit-plan geometry only (1R/2R/3R vs stop). **Not** a
      quality metric — do not use for ranking or ``final_grade``.
    - ``final_grade``: weaker of ``signal_strength`` and ``contract_quality`` only

    ``trading_active`` is False until the sharia specialist hold is lifted in
    ``recommendation.sharia`` (see README). Numbers may still be computed for
    review / Stage 4 logging prep; they must not auto-activate trading.
    """

    signal_id: str
    symbol: str
    option_symbol: str
    right: str
    strike: float
    expiry: str
    entry: float
    stop_loss: float
    targets: Tuple[float, ...]
    stop_distance_pct: float
    reward_risk: float
    reward_risk_targets: Tuple[float, ...]
    final_grade: str
    signal_strength: str
    contract_quality: str
    trading_active: bool
    inactive_reason: Optional[str]
    premium: float
    bid: float
    ask: float
    signal: str
    signal_time: str

    def __post_init__(self) -> None:
        if self.final_grade not in GRADE_VALUES:
            raise ValueError(f"invalid final_grade: {self.final_grade}")
        if self.contract_quality not in CONTRACT_QUALITY_VALUES:
            raise ValueError(f"invalid contract_quality: {self.contract_quality}")
        if self.signal_strength not in GRADE_VALUES:
            raise ValueError(f"invalid signal_strength: {self.signal_strength}")
        if not self.targets:
            raise ValueError("targets must be non-empty")
        if len(self.reward_risk_targets) != len(self.targets):
            raise ValueError("reward_risk_targets length must match targets")
        if float(self.stop_distance_pct) < 0:
            raise ValueError("stop_distance_pct must be >= 0")
        if self.trading_active and self.inactive_reason:
            raise ValueError("active recommendation cannot carry inactive_reason")
        if not self.trading_active and not self.inactive_reason:
            raise ValueError("inactive recommendation requires inactive_reason")

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        # JSON-friendly tuples → lists
        out["targets"] = list(self.targets)
        out["reward_risk_targets"] = list(self.reward_risk_targets)
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Stage3Recommendation":
        targets = data.get("targets")
        if not isinstance(targets, Sequence) or isinstance(targets, (str, bytes)):
            raise ValueError("targets must be a sequence of numbers")
        rr_targets = data.get("reward_risk_targets")
        if rr_targets is None:
            rr_targets = ()
        if not isinstance(rr_targets, Sequence) or isinstance(rr_targets, (str, bytes)):
            raise ValueError("reward_risk_targets must be a sequence of numbers")
        return cls(
            signal_id=str(data["signal_id"]),
            symbol=str(data["symbol"]).upper(),
            option_symbol=str(data["option_symbol"]),
            right=str(data["right"]).lower(),
            strike=float(data["strike"]),
            expiry=str(data["expiry"])[:10],
            entry=float(data["entry"]),
            stop_loss=float(data["stop_loss"]),
            targets=tuple(float(x) for x in targets),
            stop_distance_pct=float(data["stop_distance_pct"]),
            reward_risk=float(data["reward_risk"]),
            reward_risk_targets=tuple(float(x) for x in rr_targets),
            final_grade=str(data["final_grade"]).upper(),
            signal_strength=str(data["signal_strength"]).upper(),
            contract_quality=str(data["contract_quality"]).upper(),
            trading_active=bool(data["trading_active"]),
            inactive_reason=(
                None
                if data.get("inactive_reason") is None
                else str(data["inactive_reason"])
            ),
            premium=float(data["premium"]),
            bid=float(data["bid"]),
            ask=float(data["ask"]),
            signal=str(data["signal"]).lower(),
            signal_time=str(data["signal_time"]),
        )
