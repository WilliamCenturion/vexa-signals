import unittest
import numpy as np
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

    def test_flexible_thresholds_are_less_restrictive_than_old_engine(self):
        self.assertEqual(CONFIG.ema_fast, 20)
        self.assertEqual(CONFIG.ema_slow, 50)
        self.assertEqual(CONFIG.breakout_lookback, 12)
        self.assertEqual(CONFIG.min_relative_volume, 0.65)
        self.assertEqual(CONFIG.min_volume_24h_usd, 2_000_000)

    def test_signal_can_be_generated_from_non_hyperliquid_venue(self):
        # Rising 1H context with a recent structural low inside the configured
        # ATR stop-distance limits. The 5M fixture supplies the entry trigger.
        h1 = []
        for i in range(120):
            close = 100 + i * 0.004
            h1.append({
                "timestamp": i * 3_600_000,
                "open": close - 0.04, "high": close + 0.08,
                "low": close - 0.08, "close": close, "volume": 1000.0,
            })
        candles_1h = pd.DataFrame(h1)

        # 5M upward drift with oscillation; the last candle reclaims momentum
        # with above-average volume, allowing a PULLBACK or MOMENTUM setup.
        m5 = []
        for i in range(100):
            close = 100 + i * 0.004 + np.sin(i * 0.55) * 0.025
            m5.append({
                "timestamp": i * 300_000,
                "open": close - 0.006, "high": close + 0.025,
                "low": close - 0.035, "close": close, "volume": 100.0,
            })
        m5[-1]["open"] = m5[-2]["close"] - 0.025
        m5[-1]["close"] = m5[-2]["close"] + 0.025
        m5[-1]["high"] = m5[-1]["close"] + 0.008
        m5[-1]["low"] = m5[-1]["open"] - 0.008
        m5[-1]["volume"] = 180.0
        candles_5m = pd.DataFrame(m5)

        signal = generate_signal(
            "BTC", candles_1h, candles_5m, 20_000_000,
            exchange="Binance", quote_currency="USDT",
        )
        self.assertIsNotNone(signal, "Expected at least one valid pullback/momentum setup")
        self.assertEqual(signal["exchange"], "Binance")
        self.assertEqual(signal["margin_currency"], "USDT")
        self.assertIn(signal["setup_type"], {"BREAKOUT", "PULLBACK", "MOMENTUM"})
        expected_tp1 = signal["preco_entrada"] + CONFIG.take_profit_1_r * (
            signal["preco_entrada"] - signal["stop_loss"]
        )
        expected_tp2 = signal["preco_entrada"] + CONFIG.take_profit_2_r * (
            signal["preco_entrada"] - signal["stop_loss"]
        )
        self.assertAlmostEqual(signal["take_profit_1"], expected_tp1, places=8)
        self.assertAlmostEqual(signal["take_profit_2"], expected_tp2, places=8)


if __name__ == "__main__":
    unittest.main()
