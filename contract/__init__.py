"""Stage 2: option contract selection with hard pass/fail gates."""

from .models import (
    OptionCandidate,
    Stage1Signal,
    Stage2Contract,
    Stage2ContractResult,
)
from .select import select_contract

__all__ = [
    "OptionCandidate",
    "Stage1Signal",
    "Stage2Contract",
    "Stage2ContractResult",
    "select_contract",
]
