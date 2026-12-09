-- VEXA Paper Trading: cursor for progressive stop management.
-- Run once in the Supabase SQL Editor before deploying the matching app.py change.
ALTER TABLE public.paper_trades
ADD COLUMN IF NOT EXISTS management_candle_timestamp BIGINT;

-- Existing open trades resume management from the entry candle.
UPDATE public.paper_trades
SET management_candle_timestamp = candle_timestamp
WHERE management_candle_timestamp IS NULL;

ALTER TABLE public.paper_trades
ALTER COLUMN management_candle_timestamp SET DEFAULT 0;

ALTER TABLE public.paper_trades
ALTER COLUMN management_candle_timestamp SET NOT NULL;
