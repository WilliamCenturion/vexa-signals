-- VEXA: reset only the Paper Trading ledger.
-- Keeps opportunities/history and preserves the table schema.
-- Run manually in Supabase SQL Editor after confirming the target project.

begin;

delete from public.paper_trades;

commit;
