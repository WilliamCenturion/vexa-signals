# VEXA Signals

### Hyperliquid Perpetuals · Structure Breakout · USDC

VEXA is a market scanner and paper-trading research dashboard for Hyperliquid perpetual markets. It is analytical only and does not submit live orders.

## Canonical strategy

- **Trend:** 1H EMA 50 / EMA 200 alignment; price must confirm the trend.
- **Entry:** 5M close breaking the high/low of the previous 20 fully closed candles.
- **Participation:** relative volume (current closed candle volume / prior 20-candle average) must be at least 1.30x.
- **Momentum:** RSI 14 avoids extreme exhaustion against the breakout.
- **Volatility:** ATR 14 filters unusually quiet markets and oversized breakout candles.
- **Stop:** beyond the recent 10-candle 5M structure with a 0.20 ATR buffer.
- **Targets:** TP1 at 1R and TP2 at 2R.

The breakout reference uses shifted highs/lows, so the signal candle is not included in its own breakout threshold. Only closed candles are analyzed.

## Architecture

- `vexa_strategy.py`: indicators, trend, breakout, score, stop and targets.
- `app.py`: Hyperliquid market data, scanner cards, Supabase persistence, unified Paper Trading and Analytics.
- `supabase/migrations/20261210_reset_unified_structure_breakout.sql`: destructive reset of legacy records, removal of the parallel Momentum ledger, and schema update for one USDC Paper ledger.
- `tests/test_vexa_strategy.py`: causal indicator / no-lookahead tests.

## Paper Trading defaults

- Initial simulated equity: 30 USDC.
- Risk budget: 2% of current equity per trade.
- Maximum notional exposure per position: 50% of equity.
- TP1: 50% position reduction; remaining 50% targets TP2.
- Estimated taker fee: 0.05% per side.
- Assumed adverse slippage: 0.03% per fill.
- Funding is recorded as a field but historical funding accrual is not yet modeled; performance must be treated as provisional.

## Database reset

The reset migration is intentionally destructive. It clears `opportunities`, `paper_trades` and `paper_momentum_trades`, then drops the legacy Momentum table. Run it manually in the Supabase SQL Editor after deploying the matching app version. It does not delete the Supabase project or its credentials.

## Testing

```bash
python -m unittest discover -s tests -v
python -m py_compile app.py vexa_strategy.py
```

## Technology

Python 3.11+, Streamlit, pandas, NumPy, Plotly, Requests, Supabase REST API and Hyperliquid public market data.

## Disclaimer

VEXA provides research signals and simulated results only. Cryptocurrency derivatives involve substantial risk. Simulated fills, fees, slippage and funding may differ from live market conditions.
