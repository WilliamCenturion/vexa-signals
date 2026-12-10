"""VEXA unified Structure Breakout strategy. Paper/analysis only; no order execution."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any
import math
import pandas as pd
import numpy as np

@dataclass(frozen=True)
class StrategyConfig:
    trend_timeframe: str = "1h"
    entry_timeframe: str = "5m"
    ema_fast: int = 50
    ema_slow: int = 200
    breakout_lookback: int = 20
    volume_period: int = 20
    min_relative_volume: float = 1.30
    atr_period: int = 14
    rsi_period: int = 14
    min_atr_pct: float = 0.0005
    max_atr_pct: float = 0.06
    max_breakout_candle_atr: float = 2.50
    min_stop_atr: float = 0.30
    max_stop_atr: float = 3.00
    stop_structure_lookback: int = 10
    stop_atr_buffer: float = 0.20
    take_profit_1_r: float = 1.0
    take_profit_2_r: float = 2.0
    min_volume_24h_usd: float = 10_000_000
    cooldown_candles: int = 1

CONFIG = StrategyConfig()

def add_strategy_indicators(candles: pd.DataFrame, cfg: StrategyConfig = CONFIG) -> pd.DataFrame:
    """Indicators are causal; breakout levels exclude the current candle."""
    if candles.empty:
        return candles.copy()
    d = candles.copy().sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
    close, high, low, volume = d["close"], d["high"], d["low"], d["volume"]
    d["ema_50"] = close.ewm(span=cfg.ema_fast, adjust=False).mean()
    d["ema_200"] = close.ewm(span=cfg.ema_slow, adjust=False).mean()
    previous_close = close.shift(1)
    tr = pd.concat([high-low, (high-previous_close).abs(), (low-previous_close).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1/cfg.atr_period, adjust=False).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/cfg.rsi_period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/cfg.rsi_period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    d["rsi"] = (100 - 100/(1+rs)).fillna(50)
    d["volume_sma"] = volume.rolling(cfg.volume_period).mean()
    d["rvol"] = volume / d["volume_sma"].replace(0, np.nan)
    d["breakout_high"] = high.shift(1).rolling(cfg.breakout_lookback).max()
    d["breakout_low"] = low.shift(1).rolling(cfg.breakout_lookback).min()
    return d

def generate_signal(symbol: str, candles_1h: pd.DataFrame, candles_5m: pd.DataFrame,
                    volume_24h_usd: float, funding_rate: float | None = None,
                    cfg: StrategyConfig = CONFIG) -> dict[str, Any] | None:
    """Create one signal from the last fully closed 5m candle, or return None."""
    if volume_24h_usd < cfg.min_volume_24h_usd:
        return None
    if len(candles_1h) < cfg.ema_slow + 5 or len(candles_5m) < max(
        cfg.breakout_lookback + cfg.volume_period + 5, cfg.stop_structure_lookback + 5
    ):
        return None
    h1 = add_strategy_indicators(candles_1h, cfg).iloc[-1]
    m5 = add_strategy_indicators(candles_5m, cfg)
    last = m5.iloc[-1]
    close, op, high, low = map(float, (last["close"], last["open"], last["high"], last["low"]))
    atr, rsi = float(last["atr"]), float(last["rsi"])
    rvol = float(last["rvol"]) if pd.notna(last["rvol"]) else 0.0
    prior_high, prior_low = float(last["breakout_high"]), float(last["breakout_low"])
    if not all(math.isfinite(x) and x > 0 for x in (close, atr, prior_high, prior_low, float(h1["ema_50"]), float(h1["ema_200"]))):
        return None
    candle_range = high-low
    if candle_range <= 0 or not cfg.min_atr_pct <= atr/close <= cfg.max_atr_pct:
        return None
    if candle_range/atr > cfg.max_breakout_candle_atr or rvol < cfg.min_relative_volume:
        return None
    close_location = (close-low)/candle_range
    bullish_close = close > op and close_location >= 0.70
    bearish_close = close < op and close_location <= 0.30
    trend_long = float(h1["ema_50"]) > float(h1["ema_200"]) and float(h1["close"]) > float(h1["ema_50"])
    trend_short = float(h1["ema_50"]) < float(h1["ema_200"]) and float(h1["close"]) < float(h1["ema_50"])
    long_ok = close > prior_high and bullish_close and trend_long and rsi < 75
    short_ok = close < prior_low and bearish_close and trend_short and rsi > 25
    if long_ok == short_ok:
        return None
    direction = "LONG" if long_ok else "SHORT"
    structure = m5.iloc[-(cfg.stop_structure_lookback+1):-1]
    if direction == "LONG":
        stop = float(structure["low"].min()) - cfg.stop_atr_buffer*atr
        breakout_level = prior_high
        risk = close-stop
    else:
        stop = float(structure["high"].max()) + cfg.stop_atr_buffer*atr
        breakout_level = prior_low
        risk = stop-close
    risk_atr = risk/atr if atr > 0 else math.inf
    if not math.isfinite(risk_atr) or not cfg.min_stop_atr <= risk_atr <= cfg.max_stop_atr:
        return None
    if (direction == "LONG" and stop >= close) or (direction == "SHORT" and stop <= close):
        return None
    tp1 = close + cfg.take_profit_1_r*risk if direction == "LONG" else close-cfg.take_profit_1_r*risk
    tp2 = close + cfg.take_profit_2_r*risk if direction == "LONG" else close-cfg.take_profit_2_r*risk
    if min(tp1, tp2, stop, close) <= 0:
        return None
    trend_score = 35
    breakout_score = 30
    volume_score = min(20, max(0, (rvol-1)*10))
    candle_score = 10
    momentum_score = 5 if (45 <= rsi <= 72 if direction == "LONG" else 28 <= rsi <= 55) else 0
    score = int(round(min(100, trend_score+breakout_score+volume_score+candle_score+momentum_score)))
    return {
        "timestamp": int(last["timestamp"]), "symbol": symbol, "direction": direction,
        "timeframe": cfg.entry_timeframe, "preco_entrada": close, "stop_loss": stop,
        "take_profit_1": tp1, "take_profit_2": tp2, "atr": atr,
        "score_confluencia": score,
        "motivo_sinal": f"Tendência 1H EMA 50/200 alinhada; rompimento dos 20 candles anteriores; RVOL {rvol:.2f}x; RSI {rsi:.1f}; nível {breakout_level:.8g}.",
        "rvol": rvol, "rsi": rsi, "volume_24h_usd": float(volume_24h_usd),
        "funding_rate": funding_rate, "exchange": "Hyperliquid", "margin_currency": "USDC",
    }
