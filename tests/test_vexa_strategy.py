import unittest
import pandas as pd

from vexa_strategy import CONFIG, add_strategy_indicators


class StructureBreakoutIndicatorTests(unittest.TestCase):
    def make_candles(self, count=80):
        rows = []
        for i in range(count):
            close = 100 + i * 0.05
            rows.append({
                "timestamp": i * 300_000,
                "open": close - 0.02,
                "high": close + 0.10,
                "low": close - 0.10,
                "close": close,
                "volume": 100.0,
            })
        return pd.DataFrame(rows)

    def test_breakout_reference_excludes_current_candle(self):
        candles = self.make_candles()
        enriched = add_strategy_indicators(candles, CONFIG)
        index = 40
        expected = candles["high"].iloc[index-CONFIG.breakout_lookback:index].max()
        self.assertAlmostEqual(enriched.loc[index, "breakout_high"], expected)

    def test_future_candle_change_does_not_rewrite_prior_indicators(self):
        candles = self.make_candles()
        original = add_strategy_indicators(candles, CONFIG)
        changed = candles.copy()
        changed.loc[70:, ["open", "high", "low", "close", "volume"]] *= 1.8
        revised = add_strategy_indicators(changed, CONFIG)
        for column in ("ema_50", "ema_200", "atr", "rsi", "rvol", "breakout_high", "breakout_low"):
            self.assertAlmostEqual(
                float(original.loc[60, column]),
                float(revised.loc[60, column]),
                places=10,
            )


if __name__ == "__main__":
    unittest.main()
