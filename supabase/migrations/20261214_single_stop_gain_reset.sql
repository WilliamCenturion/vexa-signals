-- VEXA: single Stop Loss + single Stop Gain Paper Trading reset.
-- Run manually in Supabase SQL Editor only after deploying the matching app version.
-- This intentionally removes old trade and opportunity history and legacy TP1/TP2 columns.
begin;

truncate table public.paper_trades, public.opportunities restart identity cascade;

alter table public.paper_trades
    drop column if exists take_profit_1,
    drop column if exists take_profit_2,
    drop column if exists tp1_hit,
    drop column if exists tp1_candle_timestamp,
    drop column if exists remaining_quantity,
    drop column if exists partial_pnl_usdc,
    drop column if exists partial_gross_pnl_usdc,
    drop column if exists partial_fees_usdc;

alter table public.opportunities
    drop column if exists take_profit_1,
    drop column if exists take_profit_2;

notify pgrst, 'reload schema';
commit;
