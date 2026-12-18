"""Stage 3: recommendation numbers from Stage1Signal + Stage2ContractResult.

Options trading recommendations are DISABLED until a sharia specialist
resolves the ruling — see ``recommendation.sharia`` and README.md.
"""

from .build import RecommendationError, build_recommendation
from .grade import contract_quality_grade, final_grade, weaker_grade
from .models import Stage3Recommendation
from .plan import PlanLimits, PremiumPlan, build_premium_plan, reward_risk_ratio
from .sharia import OPTIONS_RECOMMENDATIONS_ENABLED, trading_is_active

__all__ = [
    "OPTIONS_RECOMMENDATIONS_ENABLED",
    "PlanLimits",
    "PremiumPlan",
    "RecommendationError",
    "Stage3Recommendation",
    "build_premium_plan",
    "build_recommendation",
    "contract_quality_grade",
    "final_grade",
    "reward_risk_ratio",
    "trading_is_active",
    "weaker_grade",
]
