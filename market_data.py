"""Public multi-exchange perpetual market data adapters for VEXA.

Only public endpoints are used. No API keys and no order methods are required.
"""
from __future__ import annotations

import threading
import time
from typing import Any

import pandas as pd
import ccxt

EXCHANGES = {
    "Binance": "binanceusdm",
    "Bybit": "bybit",
    "OKX": "okx",
}
QUOTE_CURRENCIES = ("USDT", "USDC")
_INTERVAL_MS = {
    "5m": 5 * 60_000,
    "15m": 15 * 60_000,
    "1h": 60 * 60_000,
    "4h": 4 * 60 * 60_000,
    "1d": 24 * 60 * 60_000,
}
_clients: dict[str, Any] = {}
_locks: dict[str, threading.RLock] = {}
_client_lock = threading.Lock()


def _client(exchange_name: str):
    exchange_id = EXCHANGES.get(exchange_name)
    if not exchange_id:
        raise ValueError(f"Corretora não suportada: {exchange_name}")
    with _client_lock:
        if exchange_id not in _clients:
            klass = getattr(ccxt, exchange_id)
            _clients[exchange_id] = klass({
                "enableRateLimit": True,
                "timeout": 20_000,
                "options": {"defaultType": "swap"},
            })
            _locks[exchange_id] = threading.RLock()
        return _clients[exchange_id], _locks[exchange_id]


def fetch_exchange_universe(
    exchange_name: str,
    min_volume_usd: float = 2_000_000,
    max_markets: int = 35,
) -> tuple[list[dict[str, Any]], str | None]:
    """Return active linear USDT/USDC perpetual markets ranked by 24h quote volume."""
    client, lock = _client(exchange_name)
    try:
        with lock:
            markets = client.load_markets()
            tickers = client.fetch_tickers()
        rows = []
        for unified_symbol, market in markets.items():
            if not market.get("active", True):
                continue
            if not market.get("swap") or not market.get("linear"):
                continue
            quote = market.get("quote")
            if quote not in QUOTE_CURRENCIES:
                continue
            base = market.get("base")
            if not base or base in ("USDT", "USDC", "BUSD", "FDUSD", "TUSD"):
                continue
            ticker = tickers.get(unified_symbol) or {}
            last = float(ticker.get("last") or 0)
            quote_volume = ticker.get("quoteVolume")
            if quote_volume is None:
                base_volume = float(ticker.get("baseVolume") or 0)
                quote_volume = base_volume * last
            quote_volume = float(quote_volume or 0)
            if last <= 0 or quote_volume < min_volume_usd:
                continue
            info = ticker.get("info") or {}
            funding = ticker.get("fundingRate")
            if funding is None:
                raw_funding = info.get("fundingRate") or info.get("funding_rate")
                try:
                    funding = float(raw_funding) if raw_funding is not None else None
                except (TypeError, ValueError):
                    funding = None
            rows.append({
                "exchange": exchange_name,
                "symbol": str(base),
                "market_symbol": unified_symbol,
                "quote_currency": quote,
                "price": last,
                "volume_24h_usd": quote_volume,
                "funding_rate": funding,
            })
        # Keep one contract per base asset and venue. Prefer USDT when both
        # quote variants exist so historical charts resolve to the same contract.
        rows.sort(key=lambda row: (
            0 if row["quote_currency"] == "USDT" else 1,
            -row["volume_24h_usd"],
        ))
        selected = {}
        for row in rows:
            selected.setdefault(row["symbol"], row)
        ranked = sorted(selected.values(), key=lambda row: row["volume_24h_usd"], reverse=True)
        return ranked[:max_markets], None
    except Exception as exc:
        return [], f"{exchange_name}: {type(exc).__name__}: {exc}"


def resolve_market_symbol(exchange_name: str, base_symbol: str) -> str:
    """Resolve a base asset to its most liquid linear USDT/USDC perpetual symbol."""
    client, lock = _client(exchange_name)
    with lock:
        markets = client.load_markets()
    candidates = []
    for unified_symbol, market in markets.items():
        if (
            market.get("active", True)
            and market.get("swap")
            and market.get("linear")
            and market.get("base") == base_symbol
            and market.get("quote") in QUOTE_CURRENCIES
        ):
            candidates.append((0 if market.get("quote") == "USDT" else 1, unified_symbol))
    if not candidates:
        raise ValueError(f"{base_symbol}: perpétuo USDT/USDC não encontrado em {exchange_name}")
    return sorted(candidates)[0][1]


def fetch_closed_ohlcv(
    exchange_name: str,
    market_symbol: str,
    timeframe: str,
    since_ms: int,
    limit: int = 500,
) -> pd.DataFrame:
    """Fetch OHLCV and remove the currently forming candle."""
    if timeframe not in _INTERVAL_MS:
        raise ValueError(f"Timeframe não suportado: {timeframe}")
    client, lock = _client(exchange_name)
    with lock:
        rows = client.fetch_ohlcv(
            market_symbol, timeframe=timeframe, since=int(since_ms), limit=int(limit)
        )
    frame = pd.DataFrame(
        rows, columns=["timestamp", "open", "high", "low", "close", "volume"]
    )
    if frame.empty:
        return frame
    for column in ("timestamp", "open", "high", "low", "close", "volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = (
        frame.dropna()
        .drop_duplicates("timestamp")
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    interval_ms = _INTERVAL_MS[timeframe]
    current_open = (int(time.time() * 1000) // interval_ms) * interval_ms
    return frame[frame["timestamp"] < current_open].copy()


def exchange_status() -> list[str]:
    """Names of the configured public exchange sources."""
    return list(EXCHANGES)
