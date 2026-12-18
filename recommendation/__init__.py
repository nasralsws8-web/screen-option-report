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
    PlanRejected,
    PremiumPlan,
    StockPlan,
    build_stock_linked_plan,
    build_stock_plan,
    inspect_stock_levels,
    reward_risk_ratio,
    stock_reward_risk,
)
from .sharia import OPTIONS_RECOMMENDATIONS_ENABLED, trading_is_active

__all__ = [
    "OPTIONS_RECOMMENDATIONS_ENABLED",
    "MissingStockLevels",
    "PlanLimits",
    "PlanRejected",
    "PremiumPlan",
    "REQUIRED_STOCK_LEVEL_FIELDS",
    "RecommendationError",
    "Stage3Recommendation",
    "StockPlan",
    "build_recommendation",
    "build_stock_linked_plan",
    "build_stock_plan",
    "contract_quality_grade",
    "extract_stock_levels",
    "final_grade",
    "inspect_stock_levels",
    "reward_risk_ratio",
    "stock_reward_risk",
    "trading_is_active",
    "weaker_grade",
]
