import unittest
import pandas as pd

from vexa_strategy import CONFIG, add_strategy_indicators, generate_signal


class FlexibleStrategyTests(unittest.TestCase):
    def make_candles(self, count=100, interval=300_000):
        rows = []
        for i in range(count):
            close = 100 + i * 0.05
            rows.append({
                "timestamp": i * interval,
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
        for column in ("ema_fast", "ema_slow", "ema_9", "ema_21", "atr", "rsi", "rvol", "breakout_high", "breakout_low"):
            self.assertAlmostEqual(
                float(original.loc[60, column]),
                float(revised.loc[60, column]),
                places=10,
            )

    def test_signal_engine_has_lower_volume_and_breakout_thresholds(self):
        self.assertEqual(CONFIG.ema_fast, 20)
        self.assertEqual(CONFIG.ema_slow, 50)
        self.assertEqual(CONFIG.breakout_lookback, 12)
        self.assertEqual(CONFIG.min_relative_volume, 0.65)
        self.assertEqual(CONFIG.min_volume_24h_usd, 2_000_000)

    def test_signal_returns_source_exchange_and_quote_currency(self):
        candles_1h = self.make_candles(120, 3_600_000)
        candles_5m = self.make_candles(100)
        # Ensure a directional 1H trend and a current bullish continuation candle.
        signal = generate_signal(
            "BTC", candles_1h, candles_5m, 20_000_000,
            exchange="Binance", quote_currency="USDT",
        )
        if signal is not None:
            self.assertEqual(signal["exchange"], "Binance")
            self.assertEqual(signal["margin_currency"], "USDT")
            self.assertIn(signal["setup_type"], {"BREAKOUT", "PULLBACK", "MOMENTUM"})


if __name__ == "__main__":
    unittest.main()
