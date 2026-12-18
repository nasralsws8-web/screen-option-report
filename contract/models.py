"""Typed shapes matching docs/stage-data-contract.md Stage1/Stage2."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Optional


SIGNAL_VALUES = frozenset({"long", "short", "none", "pending"})
STRENGTH_VALUES = frozenset({"A", "B", "C", "D", "none"})
COMPLIANCE_VALUES = frozenset({"pass", "fail", "pending"})
RIGHT_VALUES = frozenset({"call", "put"})


def _req_str(data: Mapping[str, Any], key: str) -> str:
    if key not in data or data[key] is None:
        raise ValueError(f"missing required field: {key}")
    return str(data[key])


def _opt_num(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    return float(value)


@dataclass(frozen=True)
class Stage1Signal:
    """Stage 1 → Stage 2 input. Join key is signal_id."""

    signal_id: str
    symbol: str
    signal: str
    strength: str
    signal_time: str
    compliance_status: str
    compliance_reason: Optional[str] = None
    vwap: Optional[float] = None
    volume: Optional[float] = None
    scan_run_id: Optional[str] = None
    notes: Optional[str] = None

    def __post_init__(self) -> None:
        if self.signal not in SIGNAL_VALUES:
            raise ValueError(f"invalid signal: {self.signal}")
        if self.strength not in STRENGTH_VALUES:
            raise ValueError(f"invalid strength: {self.strength}")
        if self.compliance_status not in COMPLIANCE_VALUES:
            raise ValueError(f"invalid compliance_status: {self.compliance_status}")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Stage1Signal":
        return cls(
            signal_id=_req_str(data, "signal_id"),
            symbol=_req_str(data, "symbol").upper(),
            signal=_req_str(data, "signal").lower(),
            strength=_req_str(data, "strength"),
            signal_time=_req_str(data, "signal_time"),
            compliance_status=_req_str(data, "compliance_status").lower(),
            compliance_reason=(
                str(data["compliance_reason"])
                if data.get("compliance_reason") is not None
                else None
            ),
            vwap=_opt_num(data.get("vwap")),
            volume=_opt_num(data.get("volume")),
            scan_run_id=(
                str(data["scan_run_id"]) if data.get("scan_run_id") is not None else None
            ),
            notes=str(data["notes"]) if data.get("notes") is not None else None,
        )

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass(frozen=True)
class OptionCandidate:
    """One option quote considered for Stage 2 selection."""

    underlying: str
    option_symbol: str
    right: str
    strike: float
    expiry: str
    bid: float
    ask: float
    volume: Optional[float] = None
    open_interest: Optional[float] = None
    underlying_price: Optional[float] = None

    def __post_init__(self) -> None:
        if self.right not in RIGHT_VALUES:
            raise ValueError(f"invalid right: {self.right}")

    @property
    def premium(self) -> float:
        """Mid price in USD per share."""
        return round((float(self.bid) + float(self.ask)) / 2.0, 6)

    @property
    def spread(self) -> float:
        """Absolute ask − bid in USD."""
        return round(float(self.ask) - float(self.bid), 6)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "OptionCandidate":
        return cls(
            underlying=_req_str(data, "underlying").upper(),
            option_symbol=_req_str(data, "option_symbol"),
            right=_req_str(data, "right").lower(),
            strike=float(data["strike"]),
            expiry=_req_str(data, "expiry")[:10],
            bid=float(data["bid"]),
            ask=float(data["ask"]),
            volume=_opt_num(data.get("volume")),
            open_interest=_opt_num(data.get("open_interest")),
            underlying_price=_opt_num(data.get("underlying_price")),
        )


@dataclass(frozen=True)
class Stage2Contract:
    """contract object when Stage2ContractResult.passed is true."""

    underlying: str
    option_symbol: str
    right: str
    strike: float
    expiry: str
    premium: float
    bid: float
    ask: float
    spread: float
    volume: Optional[float] = None
    open_interest: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        out = {
            "underlying": self.underlying,
            "option_symbol": self.option_symbol,
            "right": self.right,
            "strike": self.strike,
            "expiry": self.expiry,
            "premium": self.premium,
            "bid": self.bid,
            "ask": self.ask,
            "spread": self.spread,
        }
        if self.volume is not None:
            out["volume"] = self.volume
        if self.open_interest is not None:
            out["open_interest"] = self.open_interest
        return out

    @classmethod
    def from_candidate(cls, cand: OptionCandidate) -> "Stage2Contract":
        return cls(
            underlying=cand.underlying,
            option_symbol=cand.option_symbol,
            right=cand.right,
            strike=float(cand.strike),
            expiry=cand.expiry,
            premium=cand.premium,
            bid=float(cand.bid),
            ask=float(cand.ask),
            spread=cand.spread,
            volume=cand.volume,
            open_interest=cand.open_interest,
        )


@dataclass(frozen=True)
class Stage2ContractResult:
    """Stage 2 output. Join to Stage 1 via signal_id."""

    signal_id: str
    symbol: str
    passed: bool
    fail_reason: Optional[str]
    contract: Optional[Stage2Contract] = None

    def __post_init__(self) -> None:
        if self.passed:
            if self.fail_reason is not None:
                raise ValueError("passed result must have fail_reason=null")
            if self.contract is None:
                raise ValueError("passed result requires contract")
        else:
            if self.fail_reason is None:
                raise ValueError("failed result requires fail_reason")
            if self.contract is not None:
                raise ValueError("failed result must have contract=null")

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal_id": self.signal_id,
            "symbol": self.symbol,
            "passed": self.passed,
            "fail_reason": self.fail_reason,
            "contract": self.contract.to_dict() if self.contract else None,
        }

    @classmethod
    def pass_result(
        cls, signal: Stage1Signal, contract: Stage2Contract
    ) -> "Stage2ContractResult":
        return cls(
            signal_id=signal.signal_id,
            symbol=signal.symbol,
            passed=True,
            fail_reason=None,
            contract=contract,
        )

    @classmethod
    def fail_result(cls, signal: Stage1Signal, reason: str) -> "Stage2ContractResult":
        return cls(
            signal_id=signal.signal_id,
            symbol=signal.symbol,
            passed=False,
            fail_reason=reason,
            contract=None,
        )


@dataclass(frozen=True)
class GateLimits:
    """Hard thresholds. Any miss rejects; no compensatory scoring.

    TEMPORARY / TUNABLE: these defaults mirror the legacy screener starting
    values only. Keep them as-is until Stage 4 tracking outcomes accumulate;
    then retune from measured pass rates and P&L — do not treat the numbers
    below as permanent product policy.
    """

    # --- temporary defaults (retune after stage4 tracking data) ---
    max_spread_pct: float = 0.10  # TEMP: starting ≤10% ask; retune post-stage4
    min_open_interest: float = 500.0  # TEMP: starting OI floor; retune post-stage4
    prem_min: float = 1.00  # TEMP: starting premium floor USD; retune post-stage4
    prem_max: float = 3.00  # TEMP: starting premium cap USD; retune post-stage4
    max_premium_to_price: float = 0.05  # TEMP: premium/spot ≤5%; retune post-stage4
    max_dte: int = 10  # TEMP: starting DTE cap; retune post-stage4
    min_dte: int = 1  # TEMP: reject same-day unless allow_zero_dte; retune post-stage4
    allow_zero_dte: bool = False  # TEMP: 0DTE off until stage4 evidence says otherwise
    max_stock_price: float = 500.0  # TEMP: underlying sanity cap; retune post-stage4
    extras: dict[str, Any] = field(default_factory=dict)
