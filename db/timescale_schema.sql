CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS assets (
  symbol TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  binance_symbol TEXT NOT NULL UNIQUE,
  coinbase_product TEXT NOT NULL UNIQUE,
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO assets(symbol,name,binance_symbol,coinbase_product) VALUES
 ('BTC','Bitcoin','BTCUSDT','BTC-USD'),
 ('ETH','Ethereum','ETHUSDT','ETH-USD'),
 ('SOL','Solana','SOLUSDT','SOL-USD') ON CONFLICT(symbol) DO NOTHING;

CREATE TABLE IF NOT EXISTS price_ticks (
  time TIMESTAMPTZ NOT NULL,
  symbol TEXT NOT NULL CONSTRAINT price_ticks_asset_fk REFERENCES assets(symbol),
  source TEXT NOT NULL CHECK (source IN ('binance', 'coinbase')),
  price DOUBLE PRECISION NOT NULL CHECK (price > 0),
  quantity DOUBLE PRECISION NOT NULL CHECK (quantity > 0),
  ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  trade_id TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (time, source, symbol)
);
SELECT create_hypertable('price_ticks', 'time', if_not_exists => TRUE, chunk_time_interval => INTERVAL '6 hours');
CREATE INDEX IF NOT EXISTS price_ticks_symbol_source_time ON price_ticks(symbol, source, time DESC);

CREATE TABLE IF NOT EXISTS price_comparisons (
  time TIMESTAMPTZ NOT NULL,
  event_id TEXT NOT NULL,
  symbol TEXT NOT NULL CONSTRAINT price_comparisons_asset_fk REFERENCES assets(symbol),
  price_a DOUBLE PRECISION,
  price_b DOUBLE PRECISION,
  diff DOUBLE PRECISION,
  diff_pct DOUBLE PRECISION,
  status TEXT NOT NULL CHECK (status IN ('fresh', 'stale', 'waiting')),
  PRIMARY KEY (time, event_id),
  CHECK ((status = 'fresh' AND price_a IS NOT NULL AND price_b IS NOT NULL AND diff IS NOT NULL AND diff_pct IS NOT NULL)
     OR (status <> 'fresh' AND diff IS NULL AND diff_pct IS NULL))
);
SELECT create_hypertable('price_comparisons', 'time', if_not_exists => TRUE, chunk_time_interval => INTERVAL '6 hours');
CREATE INDEX IF NOT EXISTS comparisons_symbol_time ON price_comparisons(symbol, time DESC);

CREATE TABLE IF NOT EXISTS discrepancy_alerts (
  time TIMESTAMPTZ NOT NULL,
  event_id TEXT NOT NULL,
  symbol TEXT NOT NULL CONSTRAINT discrepancy_alerts_asset_fk REFERENCES assets(symbol),
  diff_pct DOUBLE PRECISION NOT NULL,
  threshold DOUBLE PRECISION NOT NULL CHECK (threshold > 0),
  message TEXT NOT NULL,
  payload JSONB NOT NULL,
  PRIMARY KEY (time, event_id)
);
SELECT create_hypertable('discrepancy_alerts', 'time', if_not_exists => TRUE, chunk_time_interval => INTERVAL '6 hours');

-- db.setup applies migrations before enabling compression and retention policies.
