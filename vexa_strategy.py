"""VEXA flexible multi-setup strategy. Research and paper simulation only."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any
import math
import numpy as np
import pandas as pd

@dataclass(frozen=True)
class StrategyConfig:
    trend_timeframe: str = "1h"
    entry_timeframe: str = "5m"
    ema_fast: int = 20
    ema_slow: int = 50
    breakout_lookback: int = 12
    volume_period: int = 20
    min_relative_volume: float = 0.65
    atr_period: int = 14
    rsi_period: int = 14
    min_atr_pct: float = 0.0002
    max_atr_pct: float = 0.08
    max_breakout_candle_atr: float = 3.50
    min_stop_atr: float = 0.20
    max_stop_atr: float = 4.00
    stop_structure_lookback: int = 12
    stop_atr_buffer: float = 0.25
    take_profit_1_r: float = 0.75
    take_profit_2_r: float = 1.40
    min_volume_24h_usd: float = 2_000_000
    min_signal_score: int = 48

CONFIG = StrategyConfig()

def add_strategy_indicators(candles: pd.DataFrame, cfg: StrategyConfig = CONFIG) -> pd.DataFrame:
    """Calculate causal indicators; breakout references exclude the current candle."""
    if candles.empty:
        return candles.copy()
    d = candles.copy().sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
    close, high, low, volume = d["close"], d["high"], d["low"], d["volume"]
    d["ema_9"] = close.ewm(span=9, adjust=False).mean()
    d["ema_21"] = close.ewm(span=21, adjust=False).mean()
    d["ema_fast"] = close.ewm(span=cfg.ema_fast, adjust=False).mean()
    d["ema_slow"] = close.ewm(span=cfg.ema_slow, adjust=False).mean()
    previous_close = close.shift(1)
    tr = pd.concat([high-low, (high-previous_close).abs(), (low-previous_close).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1/cfg.atr_period, adjust=False).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/cfg.rsi_period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/cfg.rsi_period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    d["rsi"] = (100 - 100/(1+rs)).fillna(50)
    d["volume_sma"] = volume.shift(1).rolling(cfg.volume_period).mean()
    d["rvol"] = volume / d["volume_sma"].replace(0, np.nan)
    d["breakout_high"] = high.shift(1).rolling(cfg.breakout_lookback).max()
    d["breakout_low"] = low.shift(1).rolling(cfg.breakout_lookback).min()
    return d

def generate_signal(symbol: str, candles_1h: pd.DataFrame, candles_5m: pd.DataFrame,
                    volume_24h_usd: float, funding_rate: float | None = None,
                    cfg: StrategyConfig = CONFIG, exchange: str = "Hyperliquid",
                    quote_currency: str = "USDC") -> dict[str, Any] | None:
    """Detect breakout, EMA pullback reclaim, or momentum continuation on closed candles."""
    min_1h = cfg.ema_slow + 3
    min_5m = max(cfg.breakout_lookback + cfg.volume_period + 3, cfg.stop_structure_lookback + 3)
    if volume_24h_usd < cfg.min_volume_24h_usd or len(candles_1h) < min_1h or len(candles_5m) < min_5m:
        return None
    h1 = add_strategy_indicators(candles_1h, cfg).iloc[-1]
    m5 = add_strategy_indicators(candles_5m, cfg)
    last, previous = m5.iloc[-1], m5.iloc[-2]
    close, op, high, low = map(float, (last["close"], last["open"], last["high"], last["low"]))
    atr, rsi = float(last["atr"]), float(last["rsi"])
    rvol = float(last["rvol"]) if pd.notna(last["rvol"]) else 0.0
    prior_high, prior_low = float(last["breakout_high"]), float(last["breakout_low"])
    ema9, ema21 = float(last["ema_9"]), float(last["ema_21"])
    h1_fast, h1_slow, h1_close = float(h1["ema_fast"]), float(h1["ema_slow"]), float(h1["close"])
    numeric = (close, atr, prior_high, prior_low, ema9, ema21, h1_fast, h1_slow, h1_close)
    if not all(math.isfinite(v) and v > 0 for v in numeric):
        return None
    if not cfg.min_atr_pct <= atr/close <= cfg.max_atr_pct or rvol < cfg.min_relative_volume:
        return None
    candle_range = high-low
    if candle_range <= 0:
        return None
    close_location = (close-low)/candle_range
    bullish, bearish = close > op and close_location >= 0.55, close < op and close_location <= 0.45
    h1_ema_series = candles_1h["close"].ewm(span=cfg.ema_fast, adjust=False).mean()
    h1_fast_prior = float(h1_ema_series.iloc[-4])
    long_trend = (h1_fast > h1_slow and h1_close > h1_fast) or (h1_close > h1_fast and h1_fast >= h1_fast_prior)
    short_trend = (h1_fast < h1_slow and h1_close < h1_fast) or (h1_close < h1_fast and h1_fast <= h1_fast_prior)
    breakout_long = close > prior_high and bullish and candle_range/atr <= cfg.max_breakout_candle_atr
    breakout_short = close < prior_low and bearish and candle_range/atr <= cfg.max_breakout_candle_atr
    pullback_long = long_trend and float(previous["low"]) <= float(previous["ema_21"])*1.003 and close > ema9 and bullish
    pullback_short = short_trend and float(previous["high"]) >= float(previous["ema_21"])*0.997 and close < ema9 and bearish
    momentum_long = long_trend and close > ema9 and close > float(previous["close"]) and bullish and 48 <= rsi <= 82
    momentum_short = short_trend and close < ema9 and close < float(previous["close"]) and bearish and 18 <= rsi <= 52
    long_hits = [name for valid, name in [(breakout_long and long_trend, "BREAKOUT"), (pullback_long, "PULLBACK"), (momentum_long, "MOMENTUM")] if valid]
    short_hits = [name for valid, name in [(breakout_short and short_trend, "BREAKOUT"), (pullback_short, "PULLBACK"), (momentum_short, "MOMENTUM")] if valid]
    if bool(long_hits) == bool(short_hits):
        return None
    direction = "LONG" if long_hits else "SHORT"
    setup = (long_hits or short_hits)[0]
    if (direction == "LONG" and rsi >= 86) or (direction == "SHORT" and rsi <= 14):
        return None
    # Stop estrutural usa o contexto de 1H; a entrada continua sendo 5M.
    # Exclui o candle 1H ainda em formação e aplica buffer baseado no ATR de 1H.
    h1_indicators = add_strategy_indicators(candles_1h, cfg)
    h1_atr = float(h1_indicators.iloc[-1]["atr"])
    h1_structure = h1_indicators.iloc[-(cfg.stop_structure_lookback+1):-1]
    if h1_structure.empty or not math.isfinite(h1_atr) or h1_atr <= 0:
        return None
    stop = (
        float(h1_structure["low"].min()) - cfg.stop_atr_buffer*h1_atr
        if direction == "LONG"
        else float(h1_structure["high"].max()) + cfg.stop_atr_buffer*h1_atr
    )
    risk = close-stop if direction == "LONG" else stop-close
    risk_atr = risk/h1_atr
    if not math.isfinite(risk_atr) or not cfg.min_stop_atr <= risk_atr <= cfg.max_stop_atr:
        return None
    if (direction == "LONG" and stop >= close) or (direction == "SHORT" and stop <= close):
        return None
    tp1 = close+cfg.take_profit_1_r*risk if direction == "LONG" else close-cfg.take_profit_1_r*risk
    tp2 = close+cfg.take_profit_2_r*risk if direction == "LONG" else close-cfg.take_profit_2_r*risk
    if min(tp1, tp2, stop, close) <= 0:
        return None
    trend_score = 25 if (long_trend if direction == "LONG" else short_trend) else 10
    setup_score = {"BREAKOUT": 25, "PULLBACK": 27, "MOMENTUM": 22}[setup]
    volume_score = min(18, max(0, (rvol-0.65)*18))
    rsi_score = 12 if (42 <= rsi <= 75 if direction == "LONG" else 25 <= rsi <= 58) else 5
    candle_score = 10 if (bullish if direction == "LONG" else bearish) else 0
    score = int(round(min(100, trend_score+setup_score+volume_score+rsi_score+candle_score)))
    if score < cfg.min_signal_score:
        return None
    return {
        "timestamp": int(last["timestamp"]), "symbol": symbol, "direction": direction,
        "setup_type": setup, "timeframe": cfg.entry_timeframe, "preco_entrada": close,
        "stop_loss": stop, "take_profit_1": tp1, "take_profit_2": tp2, "atr": atr,
        "score_confluencia": score,
        "motivo_sinal": f"{setup}; tendência 1H EMA {cfg.ema_fast}/{cfg.ema_slow}; RVOL {rvol:.2f}x; RSI {rsi:.1f}; risco {risk_atr:.2f} ATR.",
        "rvol": rvol, "rsi": rsi, "volume_24h_usd": float(volume_24h_usd),
        "funding_rate": funding_rate, "exchange": exchange, "margin_currency": quote_currency,
    }
