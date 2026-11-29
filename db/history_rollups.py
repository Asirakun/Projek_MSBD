"""Build the additive history rollups without restarting the existing pipeline."""

import asyncio
import logging
from datetime import timedelta
from pathlib import Path

import asyncpg

from crypto.config import get_settings

log = logging.getLogger(__name__)
ROLLUPS = ("price_ticks_5s", "price_comparisons_5s")


async def install_history_rollups(connection: asyncpg.Connection):
    # The caller holds the same advisory lock as db.setup.
    if await connection.fetchval("SELECT EXISTS(SELECT 1 FROM schema_migrations WHERE version = 4)"):
        return
    migration = Path(__file__).with_name("migrations") / "004_history_rollups.sql"
    await connection.execute(migration.read_text(encoding="utf-8"))
    end = await connection.fetchval("SELECT time_bucket(INTERVAL '5 seconds', NOW() - INTERVAL '1 minute')")
    start = end - timedelta(hours=26)
    for view in ROLLUPS:
        log.info("Refreshing recent history for %s", view)
        lower = start
        while lower < end:
            upper = min(lower + timedelta(hours=6), end)
            await connection.execute(
                "CALL refresh_continuous_aggregate($1::regclass, $2::timestamptz, $3::timestamptz)",
                view, lower, upper,
            )
            lower = upper
    for view, delay in zip(ROLLUPS, (15, 45), strict=True):
        await connection.execute("""
            SELECT add_continuous_aggregate_policy(
                $1::regclass, start_offset => INTERVAL '26 hours', end_offset => INTERVAL '1 minute',
                schedule_interval => INTERVAL '1 minute', initial_start => NOW() + $2::interval,
                if_not_exists => TRUE
            )
        """, view, timedelta(seconds=delay))
        await connection.execute(
            "SELECT add_retention_policy($1::regclass, INTERVAL '2 days', if_not_exists => TRUE)", view,
        )
    await connection.execute("INSERT INTO schema_migrations(version) VALUES(4) ON CONFLICT DO NOTHING")


async def migrate():
    connection = await asyncpg.connect(get_settings().timescale_dsn, timeout=5, command_timeout=120)
    try:
        await connection.execute("SELECT pg_advisory_lock(hashtext('crosstick:setup'))")
        await install_history_rollups(connection)
    finally:
        await connection.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(migrate())
