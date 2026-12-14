# VEXA Signals

### Multi-exchange Perpetual Scanner · USDT / USDC · Unified USDC Paper

VEXA is a public-market scanner and paper-trading research dashboard. It reads public linear perpetual markets from Hyperliquid, Binance USD-M, Bybit and OKX. It does not submit live orders.

## Market coverage

- Hyperliquid remains the canonical venue for the unified USDC Paper Trading ledger.
- Binance USD-M, Bybit Linear and OKX USDT/USDC swaps are scanned as independent signal sources.
- Only active linear perpetual contracts quoted in USDT or USDC are included.
- Markets are ranked by 24-hour quote volume per venue; each venue can fail independently without stopping the others.
- A token listed on multiple exchanges can produce separate venue-specific signals. These are not duplicate fills: prices, candles and liquidity differ by venue.
- Scanner opportunities are persisted with their source exchange. Paper Trading remains limited to Hyperliquid because its current execution and candle-management model is Hyperliquid-specific.

## Flexible signal engine

The single strategy engine recognizes three setup families:

- **Breakout:** closed 5M candle breaks the previous 12-candle high/low in the 1H trend direction.
- **Pullback:** price tests the 5M EMA 21 area and reclaims EMA 9 in the 1H trend direction.
- **Momentum continuation:** price resumes beyond EMA 9 with directional candle confirmation.

Trend uses a more responsive 1H EMA 20/50 structure. RVOL, RSI, ATR and stop distance contribute to signal qualification and scoring without the former requirement for every strict breakout condition to align. Only closed candles are used.

## Architecture

- `vexa_strategy.py`: indicators, three setup families, scoring, stop and targets.
- `market_data.py`: public CCXT adapters for Binance USD-M, Bybit Linear and OKX.
- `app.py`: Hyperliquid native data, multi-exchange universe, scanner cards, Supabase persistence, Hyperliquid-only unified Paper Trading and Analytics.
- `supabase/migrations/20261210_reset_unified_structure_breakout.sql`: reset of legacy records and unified USDC Paper schema.

## Paper Trading defaults

- Initial simulated equity: 30 USDC.
- Position sizing: dynamically allocates available simulated equity across up to five open positions.
- One structural Stop Loss per position.
- One Stop Gain at an 8.33% price move from entry (e.g. 60 to 65), configurable in `StrategyConfig.take_profit_pct`.
- No partial exits, TP1 or TP2.
- Estimated taker fee: 0.05% per side.
- Assumed adverse slippage: 0.03% per fill.
- Paper Trading opens only Hyperliquid signals. Signals from other venues remain visible and are stored for analysis.
- Historical funding accrual is not modeled; results are provisional.

## Configuration and limitations

- All exchange integrations use public endpoints; no exchange API keys are required.
- Exchange API availability, rate limits, symbol coverage and reported 24h volume can differ.
- USDT and USDC quote volumes are treated as approximately USD-equivalent for universe ranking; they are not summed across exchanges into one liquidity number.
- Exchange-specific signals must be evaluated separately. Similar symbols across venues can have different contract specifications and fills.

## Testing

```bash
python -m unittest discover -s tests -v
python -m py_compile app.py vexa_strategy.py market_data.py
```

## Disclaimer

VEXA provides research signals and simulated results only. Cryptocurrency derivatives involve substantial risk. Simulated fills, fees, slippage and funding may differ from live market conditions.
