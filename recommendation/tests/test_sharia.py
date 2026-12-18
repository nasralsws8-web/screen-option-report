"""Options recommendations must stay inactive until sharia clearance."""

from __future__ import annotations

import os
import unittest

from recommendation import sharia
from recommendation.sharia import (
    INACTIVE_REASON,
    OPTIONS_RECOMMENDATIONS_ENABLED,
    inactive_reason,
    trading_is_active,
)


class TestShariaHold(unittest.TestCase):
    def test_enabled_flag_is_hardcoded_false(self):
        self.assertIs(OPTIONS_RECOMMENDATIONS_ENABLED, False)

    def test_trading_is_inactive(self):
        self.assertFalse(trading_is_active())
        self.assertEqual(inactive_reason(), INACTIVE_REASON)

    def test_env_cannot_activate_trading(self):
        """A mis-set env/secret must not flip trading on."""
        keys = (
            "OPTIONS_RECOMMENDATIONS_ENABLED",
            "OPTIONS_TRADING_ACTIVE",
            "ENABLE_OPTIONS_RECOMMENDATIONS",
        )
        prior = {k: os.environ.get(k) for k in keys}
        try:
            for k in keys:
                os.environ[k] = "1"
            self.assertFalse(trading_is_active())
            self.assertIs(sharia.OPTIONS_RECOMMENDATIONS_ENABLED, False)
        finally:
            for k, v in prior.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
