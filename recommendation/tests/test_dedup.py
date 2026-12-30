"""Same-symbol open recommendation blocks a new rec in either direction."""

from __future__ import annotations

import unittest

from recommendation.dedup import (
    SKIP_OPEN_POSITION_SAME_SYMBOL,
    skip_new_recommendation_reason,
)


class TestOpenPositionSameSymbol(unittest.TestCase):
    def test_open_long_blocks_short_on_same_symbol(self):
        reason = skip_new_recommendation_reason(
            symbol="AMD",
            signal="short",
            open_symbols={"AMD"},
        )
        self.assertEqual(reason, SKIP_OPEN_POSITION_SAME_SYMBOL)

    def test_open_long_blocks_another_long(self):
        reason = skip_new_recommendation_reason(
            symbol="amd",
            signal="long",
            open_symbols={"AMD"},
        )
        self.assertEqual(reason, SKIP_OPEN_POSITION_SAME_SYMBOL)

    def test_other_symbol_is_not_blocked(self):
        reason = skip_new_recommendation_reason(
            symbol="NVDA",
            signal="short",
            open_symbols={"AMD"},
        )
        self.assertIsNone(reason)

    def test_none_signal_is_not_a_new_recommendation(self):
        reason = skip_new_recommendation_reason(
            symbol="AMD",
            signal="none",
            open_symbols={"AMD"},
        )
        self.assertIsNone(reason)


if __name__ == "__main__":
    unittest.main()
