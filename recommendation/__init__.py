"""Stage 3: recommendation numbers from Stage1Signal + Stage2ContractResult.

Options trading recommendations are DISABLED until a sharia specialist
resolves the ruling — see ``recommendation.sharia`` and README.md.
"""

from .build import RecommendationError, build_recommendation, extract_stock_levels
from .grade import contract_quality_grade, final_grade, weaker_grade
from .models import Stage3Recommendation
from .plan import (
    REQUIRED_STOCK_LEVEL_FIELDS,
    MissingStockLevels,
    PlanLimits,
    PremiumPlan,
    build_stock_linked_plan,
    inspect_stock_levels,
    reward_risk_ratio,
)
from .sharia import OPTIONS_RECOMMENDATIONS_ENABLED, trading_is_active

__all__ = [
    "OPTIONS_RECOMMENDATIONS_ENABLED",
    "MissingStockLevels",
    "PlanLimits",
    "PremiumPlan",
    "REQUIRED_STOCK_LEVEL_FIELDS",
    "RecommendationError",
    "Stage3Recommendation",
    "build_recommendation",
    "build_stock_linked_plan",
    "contract_quality_grade",
    "extract_stock_levels",
    "final_grade",
    "inspect_stock_levels",
    "reward_risk_ratio",
    "trading_is_active",
    "weaker_grade",
]
