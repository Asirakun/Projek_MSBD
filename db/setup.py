"""Initialize schema and apply the configured retention policy (safe to rerun)."""

import asyncio
from datetime import timedelta
from pathlib import Path

import asyncpg

from crypto.config import get_settings


async def setup():
    settings = get_settings()
    connection = await asyncpg.connect(settings.timescale_dsn)
    try:
        schema = Path(__file__).with_name("timescale_schema.sql").read_text(encoding="utf-8")
        await connection.execute(schema)
        migration = Path(__file__).with_name("migrations") / "002_multi_asset.sql"
        await connection.execute(migration.read_text(encoding="utf-8"))
        for table in ("price_ticks", "price_comparisons", "discrepancy_alerts"):
            await connection.execute("SELECT remove_retention_policy($1::regclass, if_exists => TRUE)", table)
            await connection.execute(
                "SELECT add_retention_policy($1::regclass, $2::interval)",
                table, timedelta(days=settings.retention_days),
            )
    finally:
        await connection.close()


if __name__ == "__main__":
    asyncio.run(setup())
