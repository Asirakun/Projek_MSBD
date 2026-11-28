-- Run on a restored staging database first; take a pg_dump before production cutover.
-- PostgreSQL DDL is transactional. A busy database aborts rather than waiting indefinitely.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '120s';
SELECT pg_advisory_xact_lock(hashtext('crosstick:multi-asset:v2'));

CREATE TABLE IF NOT EXISTS assets (
  symbol TEXT PRIMARY KEY, name TEXT NOT NULL,
  binance_symbol TEXT NOT NULL UNIQUE, coinbase_product TEXT NOT NULL UNIQUE,
  enabled BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO assets(symbol,name,binance_symbol,coinbase_product) VALUES
 ('BTC','Bitcoin','BTCUSDT','BTC-USD'), ('ETH','Ethereum','ETHUSDT','ETH-USD'),
 ('SOL','Solana','SOLUSDT','SOL-USD') ON CONFLICT(symbol) DO NOTHING;

-- Even a no-op DROP CONSTRAINT can be rejected on compressed hypertables.
DO $$
DECLARE target_table TEXT;
DECLARE constraint_name TEXT;
BEGIN
  FOREACH target_table IN ARRAY ARRAY['price_ticks','price_comparisons'] LOOP
    constraint_name := target_table || '_symbol_check';
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname=constraint_name AND conrelid=target_table::regclass) THEN
      EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I',target_table,constraint_name);
    END IF;
  END LOOP;
END $$;

DO $$
DECLARE target_table TEXT;
DECLARE constraint_name TEXT;
BEGIN
  FOREACH target_table IN ARRAY ARRAY['price_ticks','price_comparisons','discrepancy_alerts'] LOOP
    constraint_name := target_table || '_asset_fk';
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname=constraint_name AND conrelid=target_table::regclass) THEN
      EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I FOREIGN KEY(symbol) REFERENCES assets(symbol) NOT VALID',target_table,constraint_name);
    END IF;
  END LOOP;
END $$;
CREATE INDEX IF NOT EXISTS alerts_symbol_time ON discrepancy_alerts(symbol,time DESC);
CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
INSERT INTO schema_migrations(version) VALUES(2) ON CONFLICT DO NOTHING;
COMMIT;

-- Validate separately after expansion so no long scan extends the DDL transaction.
DO $$
DECLARE target_table TEXT;
DECLARE constraint_name TEXT;
BEGIN
  FOREACH target_table IN ARRAY ARRAY['price_ticks','price_comparisons','discrepancy_alerts'] LOOP
    constraint_name := target_table || '_asset_fk';
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname=constraint_name AND conrelid=target_table::regclass AND NOT convalidated) THEN
      EXECUTE format('ALTER TABLE %I VALIDATE CONSTRAINT %I',target_table,constraint_name);
    END IF;
  END LOOP;
END $$;
