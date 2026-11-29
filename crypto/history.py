"""Durable history adapters. Writes are idempotent for at-least-once Kafka delivery."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiosqlite
import asyncpg

from crypto.domain import Alert, Comparison, Tick, epoch_ms
from crypto.assets import ASSETS


class SqliteHistory:
    def __init__(self, path: str, retention_days: int = 7):
        self.path = path
        self.retention_days = retention_days
        self.db: aiosqlite.Connection | None = None

    async def start(self):
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = await aiosqlite.connect(self.path, isolation_level=None)
        self.db.row_factory = aiosqlite.Row
        await self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA busy_timeout=3000;
        CREATE TABLE IF NOT EXISTS price_ticks (
          timestamp INTEGER NOT NULL, source TEXT NOT NULL, price REAL NOT NULL,
          quantity REAL NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(timestamp, source));
        CREATE TABLE IF NOT EXISTS price_comparisons (
          timestamp INTEGER NOT NULL, event_id TEXT NOT NULL, price_binance REAL,
          price_coinbase REAL, diff REAL, diff_pct REAL, status TEXT NOT NULL,
          payload TEXT NOT NULL, PRIMARY KEY(timestamp, event_id));
        CREATE TABLE IF NOT EXISTS discrepancy_alerts (
          id TEXT PRIMARY KEY, timestamp INTEGER NOT NULL, payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ix_alert_time ON discrepancy_alerts(timestamp);
        """)
        await self._migrate_multi_asset()
        await self.prune()

    async def _migrate_multi_asset(self):
        """Atomic v1 -> v2 migration; a disk backup is taken before changing legacy data."""
        cursor = await self.db.execute("PRAGMA table_info(price_ticks)")
        legacy = "symbol" not in {row[1] for row in await cursor.fetchall()}
        cursor = await self.db.execute("SELECT COUNT(*) FROM price_ticks")
        has_data = (await cursor.fetchone())[0] > 0
        if legacy and has_data and self.path != ":memory:":
            backup_path = f"{self.path}.phase1-backup-{epoch_ms()}"
            async with aiosqlite.connect(backup_path) as backup:
                await self.db.backup(backup)
        await self.db.execute("PRAGMA foreign_keys=OFF")
        await self.db.execute("BEGIN IMMEDIATE")
        try:
            await self.db.execute("""CREATE TABLE IF NOT EXISTS assets (
              symbol TEXT PRIMARY KEY, name TEXT NOT NULL, binance_symbol TEXT UNIQUE NOT NULL,
              coinbase_product TEXT UNIQUE NOT NULL, enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)))""")
            await self.db.executemany("INSERT OR IGNORE INTO assets VALUES(?,?,?,?,1)", [
                (a.symbol, a.name, a.binance_symbol, a.coinbase_product) for a in ASSETS.values()
            ])
            if legacy:
                await self.db.execute("ALTER TABLE price_ticks RENAME TO price_ticks_phase1")
                await self.db.execute("""CREATE TABLE price_ticks (
                  timestamp INTEGER NOT NULL, source TEXT NOT NULL, price REAL NOT NULL,
                  quantity REAL NOT NULL, payload TEXT NOT NULL, symbol TEXT NOT NULL DEFAULT 'BTC' REFERENCES assets(symbol),
                  PRIMARY KEY(symbol,timestamp,source))""")
                await self.db.execute("""INSERT INTO price_ticks(timestamp,source,price,quantity,payload,symbol)
                  SELECT timestamp,source,price,quantity,payload,'BTC' FROM price_ticks_phase1""")
                await self.db.execute("DROP TABLE price_ticks_phase1")
            for table in ("price_comparisons", "discrepancy_alerts"):
                cursor = await self.db.execute(f"PRAGMA table_info({table})")
                if "symbol" not in {row[1] for row in await cursor.fetchall()}:
                    await self.db.execute(f"ALTER TABLE {table} ADD COLUMN symbol TEXT NOT NULL DEFAULT 'BTC' REFERENCES assets(symbol)")
            for table in ("price_ticks", "price_comparisons", "discrepancy_alerts"):
                await self.db.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_symbol_time ON {table}(symbol,timestamp DESC)")
            await self.db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,applied_at INTEGER NOT NULL)")
            await self.db.execute("INSERT OR IGNORE INTO schema_migrations VALUES(2,?)", (epoch_ms(),))
            cursor = await self.db.execute("PRAGMA foreign_key_check")
            if await cursor.fetchall():
                raise ValueError("Asset migration failed foreign key validation")
            await self.db.commit()
        except BaseException:
            await self.db.rollback()
            raise
        finally:
            await self.db.execute("PRAGMA foreign_keys=ON")

    async def has_symbol(self, symbol: str) -> bool:
        cursor = await self.db.execute("SELECT 1 FROM price_ticks WHERE symbol=? LIMIT 1", (symbol,))
        return await cursor.fetchone() is not None

    async def close(self):
        if self.db:
            await self.db.close()

    async def write_tick(self, tick: Tick):
        await self.db.execute(
            "INSERT OR IGNORE INTO price_ticks(timestamp,source,price,quantity,payload,symbol) VALUES (?, ?, ?, ?, ?, ?)",
            (tick.source_timestamp, tick.source, tick.normalized_price_usd,
             tick.quantity, tick.model_dump_json(), tick.symbol),
        )

    async def write_comparison(self, comparison: Comparison):
        await self.db.execute(
            "INSERT OR IGNORE INTO price_comparisons(timestamp,event_id,price_binance,price_coinbase,diff,diff_pct,status,payload,symbol) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (comparison.timestamp, comparison.event_id, comparison.price_binance,
             comparison.price_coinbase, comparison.diff, comparison.diff_pct,
             comparison.status, comparison.model_dump_json(), comparison.symbol),
        )

    async def write_alert(self, alert: Alert):
        await self.db.execute(
            "INSERT OR IGNORE INTO discrepancy_alerts(id,timestamp,payload,symbol) VALUES (?, ?, ?, ?)",
            (alert.id, alert.timestamp, alert.model_dump_json(), alert.symbol),
        )

    async def comparisons(self, minutes: int = 60, bucket_seconds: int = 5, symbol: str = "BTC") -> list[dict]:
        bucket_ms = bucket_seconds * 1000
        cursor = await self.db.execute("""
          SELECT (timestamp / ?) * ? AS timestamp,
                 AVG(price_binance) AS price_binance, AVG(price_coinbase) AS price_coinbase,
                 AVG(diff) AS diff, AVG(diff_pct) AS diff_pct, MAX(ABS(diff_pct)) AS max_abs_diff_pct,
                 COUNT(*) AS samples
          FROM price_comparisons WHERE timestamp >= ? AND status = 'fresh' AND symbol = ?
          GROUP BY (timestamp / ?) ORDER BY timestamp
        """, (bucket_ms, bucket_ms, epoch_ms() - minutes * 60_000, symbol, bucket_ms))
        return [dict(row) for row in await cursor.fetchall()]

    async def ticks(self, minutes: int = 60, bucket_seconds: int = 5, symbol: str = "BTC") -> list[dict]:
        bucket_ms = bucket_seconds * 1000
        cursor = await self.db.execute("""
          WITH ordered AS (
            SELECT *, (timestamp / ?) * ? AS bucket,
                   ROW_NUMBER() OVER (PARTITION BY (timestamp / ?), source ORDER BY timestamp) AS first_tick,
                   ROW_NUMBER() OVER (PARTITION BY (timestamp / ?), source ORDER BY timestamp DESC) AS last_tick
            FROM price_ticks WHERE timestamp >= ? AND symbol = ?
          )
          SELECT bucket AS timestamp, source, AVG(price) AS price,
                 MAX(CASE WHEN first_tick = 1 THEN price END) AS open,
                 MAX(price) AS high, MIN(price) AS low,
                 MAX(CASE WHEN last_tick = 1 THEN price END) AS close,
                 SUM(quantity) AS quantity, COUNT(*) AS samples
          FROM ordered GROUP BY bucket, source
          ORDER BY timestamp, source
        """, (bucket_ms, bucket_ms, bucket_ms, bucket_ms, epoch_ms() - minutes * 60_000, symbol))
        return [dict(row) for row in await cursor.fetchall()]

    async def binance_window_starts(self, symbols: tuple[str, ...], cutoff_ms: int) -> dict[str, dict]:
        points = {}
        for symbol in symbols:
            async with self.db.execute("""
                SELECT timestamp, price FROM price_ticks
                WHERE symbol = ? AND source = 'binance' AND timestamp >= ?
                ORDER BY timestamp LIMIT 1
            """, (symbol, cutoff_ms)) as cursor:
                row = await cursor.fetchone()
            if row is not None:
                points[symbol] = dict(row)
        return points

    async def alerts(self, limit: int = 10, symbol: str = "BTC") -> list[dict]:
        cursor = await self.db.execute(
            "SELECT payload FROM discrepancy_alerts WHERE symbol=? ORDER BY timestamp DESC LIMIT ?", (symbol,limit),
        )
        return [json.loads(row[0]) for row in await cursor.fetchall()]

    async def counts(self) -> dict:
        counts = {}
        for table in ("price_ticks", "price_comparisons", "discrepancy_alerts"):
            cursor = await self.db.execute(f"SELECT COUNT(*) FROM {table}")
            counts[table] = (await cursor.fetchone())[0]
        return counts

    async def prune(self):
        cutoff = epoch_ms() - self.retention_days * 86_400_000
        for table in ("price_ticks", "price_comparisons", "discrepancy_alerts"):
            await self.db.execute(f"DELETE FROM {table} WHERE timestamp < ?", (cutoff,))

    async def health(self) -> bool:
        try:
            await self.db.execute("SELECT 1")
            return True
        except Exception:
            return False


def _datetime(timestamp: int) -> datetime:
    return datetime.fromtimestamp(timestamp / 1000, UTC)


# The cutoff can fall inside a stored bucket. Read its remaining raw rows
# separately so windowed averages and candle opens keep the original semantics.
_COMPARISON_ROLLUPS = """
    WITH parts AS (
        SELECT bucket AS time, sum_a, sum_b, sum_diff, sum_pct, max_abs_diff_pct, samples
        FROM price_comparisons_5s WHERE symbol = $3 AND bucket >= $4
        UNION ALL
        SELECT time, price_a, price_b, diff, diff_pct, ABS(diff_pct), 1::bigint
        FROM price_comparisons
        WHERE symbol = $3 AND status = 'fresh' AND time >= $2 AND time < $4
    )
    SELECT (EXTRACT(EPOCH FROM time_bucket(make_interval(secs => $1::int), time))*1000)::bigint AS timestamp,
           SUM(sum_a)/SUM(samples)::double precision AS price_binance,
           SUM(sum_b)/SUM(samples)::double precision AS price_coinbase,
           SUM(sum_diff)/SUM(samples)::double precision AS diff,
           SUM(sum_pct)/SUM(samples)::double precision AS diff_pct,
           MAX(max_abs_diff_pct) AS max_abs_diff_pct, SUM(samples)::int AS samples
    FROM parts GROUP BY 1 ORDER BY 1
"""

_TICK_ROLLUPS = """
    WITH parts AS (
        SELECT bucket AS time, source, open, high, low, close, price_sum, quantity, samples
        FROM price_ticks_5s WHERE symbol = $3 AND bucket >= $4
        UNION ALL
        SELECT time, source, price, price, price, price, price, quantity, 1::bigint
        FROM price_ticks WHERE symbol = $3 AND time >= $2 AND time < $4
    )
    SELECT (EXTRACT(EPOCH FROM time_bucket(make_interval(secs => $1::int), time))*1000)::bigint AS timestamp,
           source, SUM(price_sum)/SUM(samples)::double precision AS price,
           SUM(quantity) AS quantity, SUM(samples)::int AS samples,
           first(open, time) AS open, MAX(high) AS high, MIN(low) AS low, last(close, time) AS close
    FROM parts GROUP BY 1, source ORDER BY 1, source
"""


class PostgresHistory:
    def __init__(self, dsn: str, retention_days: int = 7):
        self.dsn, self.retention_days = dsn, retention_days
        self.pool: asyncpg.Pool | None = None
        self._rollups_ready = False

    async def start(self):
        self.pool = await asyncpg.create_pool(self.dsn, min_size=1, max_size=5, timeout=5, command_timeout=10)
        views_exist = await self.pool.fetchval("""
            SELECT to_regclass('price_ticks_5s') IS NOT NULL
               AND to_regclass('price_comparisons_5s') IS NOT NULL
               AND to_regclass('schema_migrations') IS NOT NULL
        """)
        if views_exist:
            self._rollups_ready = await self.pool.fetchval(
                "SELECT EXISTS(SELECT 1 FROM schema_migrations WHERE version = 4)"
            )

    async def close(self):
        if self.pool:
            await asyncio.wait_for(self.pool.close(), timeout=8)

    async def write_tick(self, tick: Tick):
        await self.pool.execute("""
          INSERT INTO price_ticks(time,symbol,source,price,quantity,ingested_at,trade_id)
          VALUES($1,$2,$3,$4,$5,$6,$7) ON CONFLICT DO NOTHING
        """, _datetime(tick.source_timestamp), tick.symbol, tick.source,
             tick.normalized_price_usd, tick.quantity,
             datetime.fromisoformat(tick.ingested_at.replace("Z", "+00:00")), tick.trade_id)

    async def write_comparison(self, comparison: Comparison):
        await self.pool.execute("""
          INSERT INTO price_comparisons(time,event_id,symbol,price_a,price_b,diff,diff_pct,status)
          VALUES($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT DO NOTHING
        """, _datetime(comparison.timestamp), comparison.event_id, comparison.symbol,
             comparison.price_binance, comparison.price_coinbase, comparison.diff,
             comparison.diff_pct, comparison.status)

    async def write_alert(self, alert: Alert):
        await self.pool.execute("""
          INSERT INTO discrepancy_alerts(time,event_id,symbol,diff_pct,threshold,message,payload)
          VALUES($1,$2,$3,$4,$5,$6,$7::jsonb) ON CONFLICT DO NOTHING
        """, _datetime(alert.timestamp), alert.id, alert.symbol, alert.diff_pct,
             alert.threshold, alert.message, alert.model_dump_json())

    async def comparisons(self, minutes: int = 60, bucket_seconds: int = 5, symbol: str = "BTC") -> list[dict]:
        if self._rollups_ready and bucket_seconds % 5 == 0:
            return await self._fetch_rollups(_COMPARISON_ROLLUPS, minutes, bucket_seconds, symbol)
        rows = await self.pool.fetch("""
          SELECT (EXTRACT(EPOCH FROM time_bucket(make_interval(secs => $1::int),time))*1000)::bigint AS timestamp,
                 AVG(price_a) AS price_binance, AVG(price_b) AS price_coinbase,
                 AVG(diff) AS diff, AVG(diff_pct) AS diff_pct,
                 MAX(ABS(diff_pct)) AS max_abs_diff_pct, COUNT(*)::int AS samples
          FROM price_comparisons WHERE time >= NOW()-make_interval(mins => $2::int)
            AND status='fresh' AND symbol=$3 GROUP BY 1 ORDER BY 1
        """, bucket_seconds, minutes, symbol)
        return [dict(row) for row in rows]

    async def ticks(self, minutes: int = 60, bucket_seconds: int = 5, symbol: str = "BTC") -> list[dict]:
        if self._rollups_ready and bucket_seconds % 5 == 0:
            return await self._fetch_rollups(_TICK_ROLLUPS, minutes, bucket_seconds, symbol)
        rows = await self.pool.fetch("""
          SELECT (EXTRACT(EPOCH FROM time_bucket(make_interval(secs => $1::int),time))*1000)::bigint AS timestamp,
                 source,AVG(price) AS price,SUM(quantity) AS quantity,COUNT(*)::int AS samples,
                 first(price, time) AS open,
                 MAX(price) AS high, MIN(price) AS low,
                 last(price, time) AS close
          FROM price_ticks WHERE time >= NOW()-make_interval(mins => $2::int) AND symbol=$3
          GROUP BY 1,source ORDER BY 1,source
        """, bucket_seconds, minutes, symbol)
        return [dict(row) for row in rows]

    async def _fetch_rollups(self, query: str, minutes: int, bucket_seconds: int, symbol: str) -> list[dict]:
        cutoff = datetime.now(UTC) - timedelta(minutes=minutes)
        # Keep one clock for both halves of the window, and pass concrete
        # timestamps so TimescaleDB can exclude unrelated chunks.
        partial_end = cutoff.replace(microsecond=0) + timedelta(seconds=5 - cutoff.second % 5)
        rows = await self.pool.fetch(query, bucket_seconds, cutoff, symbol, partial_end)
        return [dict(row) for row in rows]

    async def binance_window_starts(self, symbols: tuple[str, ...], cutoff_ms: int) -> dict[str, dict]:
        rows = await self.pool.fetch("""
            SELECT requested.symbol, (EXTRACT(EPOCH FROM tick.time)*1000)::bigint AS timestamp, tick.price
            FROM unnest($1::text[]) AS requested(symbol)
            CROSS JOIN LATERAL (
                SELECT time, price FROM price_ticks
                WHERE symbol = requested.symbol AND source = 'binance' AND time >= $2
                ORDER BY time LIMIT 1
            ) tick
        """, symbols, _datetime(cutoff_ms))
        return {row["symbol"]: {"timestamp": row["timestamp"], "price": row["price"]} for row in rows}

    async def alerts(self, limit: int = 10, symbol: str = "BTC") -> list[dict]:
        rows = await self.pool.fetch(
            "SELECT payload FROM discrepancy_alerts WHERE symbol=$2 ORDER BY time DESC LIMIT $1", limit, symbol
        )
        return [json.loads(row["payload"]) for row in rows]

    async def counts(self) -> dict:
        # Approximate relation counts are cheap at tick frequency; never scan all 7-day ticks.
        rows = await self.pool.fetch("""
          SELECT hypertable_name AS name, approximate_row_count(
            format('%I.%I',hypertable_schema,hypertable_name)::regclass)::bigint AS count
          FROM timescaledb_information.hypertables
          WHERE hypertable_name IN ('price_ticks','price_comparisons','discrepancy_alerts')
        """)
        return {row["name"]: row["count"] for row in rows}

    async def health(self) -> bool:
        try:
            return await self.pool.fetchval("SELECT 1") == 1
        except Exception:
            return False

    async def ingestion_ready(self, symbol: str) -> bool:
        # Uses the (symbol,source,time DESC) index rather than scanning retained ticks.
        for source in ("binance", "coinbase"):
            if not await self.pool.fetchval("""
                SELECT EXISTS(SELECT 1 FROM price_ticks WHERE symbol=$1 AND source=$2
                    AND time >= NOW()-INTERVAL '30 seconds' AND time <= NOW())
            """, symbol, source):
                return False
        return await self.pool.fetchval("""
            SELECT EXISTS(SELECT 1 FROM price_comparisons WHERE symbol=$1
                AND time >= NOW()-INTERVAL '30 seconds' AND time <= NOW())
        """, symbol)
