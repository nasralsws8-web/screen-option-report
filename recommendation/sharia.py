"""Sharia hold for options trading recommendations.

HARD RULE: options recommendations stay DISABLED / inactive until a sharia
specialist resolves the ruling. Nothing in this package may auto-activate
live trading recommendations.

- ``OPTIONS_RECOMMENDATIONS_ENABLED`` is hardcoded ``False``.
- An environment variable alone must NOT turn trading on.
- Enabling requires specialist clearance **and** an explicit, user-reviewed
  code change that flips the constant below.
"""

from __future__ import annotations

# =============================================================================
# SHARIA HOLD — DO NOT AUTO-ACTIVATE
# Flip only after a sharia specialist resolves the ruling AND the user reviews
# that code change. Do not drive this from .env / CI secrets.
# =============================================================================
OPTIONS_RECOMMENDATIONS_ENABLED: bool = False

INACTIVE_REASON = "pending_sharia_specialist_ruling"


def trading_is_active() -> bool:
    """Return whether recommendations may be treated as live trading signals.

    Always False while OPTIONS_RECOMMENDATIONS_ENABLED is False. Env vars are
    intentionally ignored so a mis-set secret cannot activate trading.
    """
    return bool(OPTIONS_RECOMMENDATIONS_ENABLED)


def inactive_reason() -> str | None:
    """Human-readable hold reason, or None when trading is active."""
    if trading_is_active():
        return None
    return INACTIVE_REASON
