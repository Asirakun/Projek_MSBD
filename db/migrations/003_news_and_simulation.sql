-- Additive migration: existing market history and alert tables are untouched.
BEGIN;
SET LOCAL lock_timeout='5s';
CREATE TABLE IF NOT EXISTS users (
  id UUID PRIMARY KEY, display_name TEXT NOT NULL CHECK(length(display_name) BETWEEN 1 AND 80),
  balance NUMERIC(30,8) NOT NULL CHECK(balance>=0), created_at BIGINT NOT NULL,
  simulated BOOLEAN NOT NULL DEFAULT TRUE CHECK(simulated=TRUE)
);
CREATE TABLE IF NOT EXISTS portfolios (
  user_id UUID NOT NULL REFERENCES users(id), symbol TEXT NOT NULL REFERENCES assets(symbol),
  quantity NUMERIC(28,8) NOT NULL DEFAULT 0 CHECK(quantity>=0),
  total_cost NUMERIC(30,8) NOT NULL DEFAULT 0 CHECK(total_cost>=0),
  realized_pnl NUMERIC(30,8) NOT NULL DEFAULT 0,
  PRIMARY KEY(user_id,symbol)
);
CREATE TABLE IF NOT EXISTS trade_requests (
  id UUID PRIMARY KEY, user_id UUID NOT NULL REFERENCES users(id),
  symbol TEXT NOT NULL REFERENCES assets(symbol), side TEXT NOT NULL CHECK(side IN ('buy','sell')),
  quantity NUMERIC(28,8) NOT NULL CHECK(quantity>0), price NUMERIC(30,8) NOT NULL CHECK(price>0),
  quoted_at BIGINT NOT NULL, requested_at BIGINT NOT NULL,
  origin TEXT NOT NULL CHECK(origin IN ('manual','generator')),
  status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','filled','rejected')),
  reason TEXT, published_at BIGINT, completed_at BIGINT
);
CREATE INDEX IF NOT EXISTS trade_outbox_pending ON trade_requests(requested_at) WHERE published_at IS NULL;
CREATE INDEX IF NOT EXISTS trade_outbox_stale ON trade_requests(published_at) WHERE status='queued';
CREATE INDEX IF NOT EXISTS trade_requests_user_time ON trade_requests(user_id,requested_at DESC);
CREATE TABLE IF NOT EXISTS trades (
  id UUID PRIMARY KEY REFERENCES trade_requests(id), user_id UUID NOT NULL REFERENCES users(id),
  symbol TEXT NOT NULL REFERENCES assets(symbol), side TEXT NOT NULL CHECK(side IN ('buy','sell')),
  quantity NUMERIC(28,8) NOT NULL CHECK(quantity>0), price NUMERIC(30,8) NOT NULL CHECK(price>0),
  total_usdt NUMERIC(30,8) NOT NULL CHECK(total_usdt>0), realized_pnl NUMERIC(30,8) NOT NULL,
  executed_at BIGINT NOT NULL, simulated BOOLEAN NOT NULL DEFAULT TRUE CHECK(simulated=TRUE)
);
CREATE INDEX IF NOT EXISTS trades_user_time ON trades(user_id,executed_at DESC);
CREATE INDEX IF NOT EXISTS trades_symbol_time ON trades(symbol,executed_at DESC);
INSERT INTO schema_migrations(version) VALUES(3) ON CONFLICT DO NOTHING;
COMMIT;
