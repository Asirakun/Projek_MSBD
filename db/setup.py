"""Initialize schema and apply the configured retention policy (safe to rerun)."""

import argparse
import asyncio
from datetime import timedelta
from pathlib import Path

import asyncpg

from crypto.config import get_settings
from db.history_rollups import install_history_rollups


async def setup(settings=None, prepare_legacy=False):
    settings = settings or get_settings()
    connection = await asyncpg.connect(settings.timescale_dsn, timeout=5, command_timeout=120)
    try:
        await connection.execute("SELECT pg_advisory_lock(hashtext('crosstick:setup'))")
        schema = Path(__file__).with_name("timescale_schema.sql").read_text(encoding="utf-8")
        await connection.execute(schema)
        compressed_legacy = await connection.fetch("""
            SELECT h.hypertable_name AS name FROM timescaledb_information.hypertables h
            WHERE h.hypertable_schema=current_schema() AND h.compression_enabled
              AND h.hypertable_name IN ('price_ticks','price_comparisons','discrepancy_alerts')
              AND (EXISTS(SELECT 1 FROM pg_constraint c
                          WHERE c.conrelid=format('%I.%I',h.hypertable_schema,h.hypertable_name)::regclass
                            AND c.conname=h.hypertable_name || '_symbol_check')
                   OR NOT EXISTS(SELECT 1 FROM pg_constraint c
                                 WHERE c.conrelid=format('%I.%I',h.hypertable_schema,h.hypertable_name)::regclass
                                   AND c.conname=h.hypertable_name || '_asset_fk' AND c.convalidated))
        """)
        if compressed_legacy and not prepare_legacy:
            raise RuntimeError(
                "Legacy compressed hypertables require an offline upgrade. Stop workers, take a verified "
                "pg_dump backup and ensure free disk space, then run python -m db.setup --prepare-legacy. "
                "See docs/live-operations.md. Existing price rows have not been changed."
            )
        for row in compressed_legacy:
            table = row["name"]
            # Only fixed allowlisted table names from the query above are interpolated.
            await connection.execute("SELECT remove_compression_policy($1::regclass,if_exists=>TRUE)", table)
            await connection.execute("SELECT decompress_chunk(c,if_compressed=>TRUE) FROM show_chunks($1::regclass) c", table)
            await connection.execute(f'ALTER TABLE "{table}" SET (timescaledb.compress=false)')
        migration = Path(__file__).with_name("migrations") / "002_multi_asset.sql"
        await connection.execute(migration.read_text(encoding="utf-8"))
        await connection.execute(Path(__file__).with_name("migrations").joinpath("003_news_and_simulation.sql").read_text(encoding="utf-8"))
        from crypto.trading import seed_users
        await seed_users(connection)
        await connection.execute(Path(__file__).with_name("timescale_policies.sql").read_text(encoding="utf-8"))
        for table in ("price_ticks", "price_comparisons", "discrepancy_alerts"):
            await connection.execute("SELECT remove_retention_policy($1::regclass, if_exists => TRUE)", table)
            await connection.execute(
                "SELECT add_retention_policy($1::regclass, $2::interval)",
                table, timedelta(days=settings.retention_days),
            )
        await install_history_rollups(connection)
    finally:
        await connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-legacy", action="store_true", help="Explicit offline decompression before a legacy upgrade; take a backup first")
    asyncio.run(setup(prepare_legacy=parser.parse_args().prepare_legacy))
