"""Durable history adapters. Writes are idempotent for at-least-once Kafka delivery."""

import json
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite
import asyncpg

from crypto.domain import Alert, Comparison, Tick, epoch_ms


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
        await self.prune()

    async def close(self):
        if self.db:
            await self.db.close()

    async def write_tick(self, tick: Tick):
        await self.db.execute(
            "INSERT OR IGNORE INTO price_ticks VALUES (?, ?, ?, ?, ?)",
            (tick.source_timestamp, tick.source, tick.normalized_price_usd,
             tick.quantity, tick.model_dump_json()),
        )

    async def write_comparison(self, comparison: Comparison):
        await self.db.execute(
            "INSERT OR IGNORE INTO price_comparisons VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (comparison.timestamp, comparison.event_id, comparison.price_binance,
             comparison.price_coinbase, comparison.diff, comparison.diff_pct,
             comparison.status, comparison.model_dump_json()),
        )

    async def write_alert(self, alert: Alert):
        await self.db.execute(
            "INSERT OR IGNORE INTO discrepancy_alerts VALUES (?, ?, ?)",
            (alert.id, alert.timestamp, alert.model_dump_json()),
        )

    async def comparisons(self, minutes: int = 60, bucket_seconds: int = 5) -> list[dict]:
        bucket_ms = bucket_seconds * 1000
        cursor = await self.db.execute("""
          SELECT (timestamp / ?) * ? AS timestamp,
                 AVG(price_binance) AS price_binance, AVG(price_coinbase) AS price_coinbase,
                 AVG(diff) AS diff, AVG(diff_pct) AS diff_pct, MAX(ABS(diff_pct)) AS max_abs_diff_pct,
                 COUNT(*) AS samples
          FROM price_comparisons WHERE timestamp >= ? AND status = 'fresh'
          GROUP BY (timestamp / ?) ORDER BY timestamp
        """, (bucket_ms, bucket_ms, epoch_ms() - minutes * 60_000, bucket_ms))
        return [dict(row) for row in await cursor.fetchall()]

    async def ticks(self, minutes: int = 60, bucket_seconds: int = 5) -> list[dict]:
        bucket_ms = bucket_seconds * 1000
        cursor = await self.db.execute("""
          SELECT (timestamp / ?) * ? AS timestamp, source, AVG(price) AS price,
                 SUM(quantity) AS quantity, COUNT(*) AS samples
          FROM price_ticks WHERE timestamp >= ? GROUP BY (timestamp / ?), source
          ORDER BY timestamp, source
        """, (bucket_ms, bucket_ms, epoch_ms() - minutes * 60_000, bucket_ms))
        return [dict(row) for row in await cursor.fetchall()]

    async def alerts(self, limit: int = 10) -> list[dict]:
        cursor = await self.db.execute(
            "SELECT payload FROM discrepancy_alerts ORDER BY timestamp DESC LIMIT ?", (limit,)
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


class PostgresHistory:
    def __init__(self, dsn: str, retention_days: int = 7):
        self.dsn, self.retention_days = dsn, retention_days
        self.pool: asyncpg.Pool | None = None

    async def start(self):
        self.pool = await asyncpg.create_pool(self.dsn, min_size=1, max_size=5, command_timeout=10)

    async def close(self):
        if self.pool:
            await self.pool.close()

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

    async def comparisons(self, minutes: int = 60, bucket_seconds: int = 5) -> list[dict]:
        rows = await self.pool.fetch("""
          SELECT (EXTRACT(EPOCH FROM time_bucket(make_interval(secs => $1::int),time))*1000)::bigint AS timestamp,
                 AVG(price_a) AS price_binance, AVG(price_b) AS price_coinbase,
                 AVG(diff) AS diff, AVG(diff_pct) AS diff_pct,
                 MAX(ABS(diff_pct)) AS max_abs_diff_pct, COUNT(*)::int AS samples
          FROM price_comparisons WHERE time >= NOW()-make_interval(mins => $2::int)
            AND status='fresh' GROUP BY 1 ORDER BY 1
        """, bucket_seconds, minutes)
        return [dict(row) for row in rows]

    async def ticks(self, minutes: int = 60, bucket_seconds: int = 5) -> list[dict]:
        rows = await self.pool.fetch("""
          SELECT (EXTRACT(EPOCH FROM time_bucket(make_interval(secs => $1::int),time))*1000)::bigint AS timestamp,
                 source,AVG(price) AS price,SUM(quantity) AS quantity,COUNT(*)::int AS samples
          FROM price_ticks WHERE time >= NOW()-make_interval(mins => $2::int)
          GROUP BY 1,source ORDER BY 1,source
        """, bucket_seconds, minutes)
        return [dict(row) for row in rows]

    async def alerts(self, limit: int = 10) -> list[dict]:
        rows = await self.pool.fetch(
            "SELECT payload FROM discrepancy_alerts ORDER BY time DESC LIMIT $1", limit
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
