-- VEXA unified Structure Breakout reset.
-- DESTRUCTIVE: clears historical opportunities and both old Paper ledgers.
-- Run manually in Supabase SQL Editor after deploying the matching application version.
begin;

truncate table
    public.paper_trades,
    public.opportunities
restart identity cascade;

drop table if exists public.paper_momentum_trades;

-- Paper Trading becomes a single USDC-denominated ledger.
-- Rename legacy fields only when they exist; then guarantee the USDC fields.
do $vexa$
begin
    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'paper_trades' and column_name = 'notional_usdt'
    ) and not exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'paper_trades' and column_name = 'notional_usdc'
    ) then
        alter table public.paper_trades rename column notional_usdt to notional_usdc;
    end if;

    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'paper_trades' and column_name = 'fees_usdt'
    ) and not exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'paper_trades' and column_name = 'fees_usdc'
    ) then
        alter table public.paper_trades rename column fees_usdt to fees_usdc;
    end if;
end $vexa$;

alter table public.paper_trades
    add column if not exists notional_usdc numeric(30,12),
    add column if not exists fees_usdc numeric(20,8) not null default 0;

alter table public.paper_trades
    add column if not exists take_profit_1 numeric(30,12),
    add column if not exists take_profit_2 numeric(30,12),
    add column if not exists tp1_hit boolean not null default false,
    add column if not exists tp1_candle_timestamp bigint,
    add column if not exists remaining_quantity numeric(30,12),
    add column if not exists partial_pnl_usdc numeric(20,8) not null default 0,
    add column if not exists partial_gross_pnl_usdc numeric(20,8) not null default 0,
    add column if not exists partial_fees_usdc numeric(20,8) not null default 0,
    add column if not exists funding_usdc numeric(20,8) not null default 0,
    add column if not exists strategy text not null default 'STRUCTURE_BREAKOUT',
    add column if not exists margin_currency text not null default 'USDC';

-- Existing take_profit remains as a compatibility field and will store TP2.
update public.paper_trades
set
    take_profit_1 = coalesce(take_profit_1, take_profit),
    take_profit_2 = coalesce(take_profit_2, take_profit),
    remaining_quantity = coalesce(remaining_quantity, quantity),
    strategy = 'STRUCTURE_BREAKOUT',
    margin_currency = 'USDC';

-- Store both targets on the canonical opportunity record.
alter table public.opportunities
    add column if not exists take_profit_1 numeric(30,12),
    add column if not exists take_profit_2 numeric(30,12);

-- One signal per market/candle, regardless of direction.
alter table public.opportunities
    drop constraint if exists opportunities_exchange_symbol_timeframe_direction_candle_timestamp_key;
alter table public.opportunities
    add constraint opportunities_unique_market_candle
    unique (exchange, symbol, timeframe, candle_timestamp);

alter table public.paper_trades
    drop constraint if exists paper_trades_exchange_symbol_timeframe_direction_candle_timestamp_key;
alter table public.paper_trades
    add constraint paper_trades_unique_market_candle
    unique (exchange, symbol, timeframe, candle_timestamp);

notify pgrst, 'reload schema';

commit;
