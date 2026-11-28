"""Opt in with RUN_TIMESCALE_TESTS=1; creates and removes its own database only."""

import os
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

from crypto.config import Settings, get_settings
from db.setup import setup

pytestmark = pytest.mark.skipif(os.environ.get("RUN_TIMESCALE_TESTS") != "1", reason="Requires a real TimescaleDB and CREATEDB permission")


async def test_compressed_phase1_data_survives_upgrade_and_repeated_setup():
    settings = get_settings()
    database = "crosstick_test_" + uuid.uuid4().hex
    parts = urlsplit(settings.timescale_dsn)
    isolated = Settings(_env_file=None, timescale_dsn=urlunsplit(parts._replace(path="/" + database)))
    admin = await asyncpg.connect(settings.timescale_dsn)
    connection = None
    try:
        await admin.execute(f'CREATE DATABASE "{database}"')
        connection = await asyncpg.connect(isolated.timescale_dsn)
        # Reproduce the committed Phase 1 table definitions and policies exactly.
        legacy = Path(__file__).with_name("phase1_schema.sql").read_text(encoding="utf-8")
        await connection.execute(legacy)
        await connection.execute("""
            INSERT INTO price_ticks(time,symbol,source,price,quantity,trade_id)
              VALUES(NOW()-INTERVAL '2 days','BTC','binance',100000,1,'original');
            INSERT INTO price_comparisons(time,event_id,symbol,price_a,price_b,diff,diff_pct,status)
              VALUES(NOW()-INTERVAL '2 days','original','BTC',100000,99999,1,.001,'fresh');
            INSERT INTO discrepancy_alerts(time,event_id,symbol,diff_pct,threshold,message,payload)
              VALUES(NOW()-INTERVAL '2 days','original','BTC',.6,.5,'original','{"original":true}');
        """)
        tables = ("price_ticks", "price_comparisons", "discrepancy_alerts")
        original = {table: await connection.fetch(f'SELECT * FROM "{table}"') for table in tables}
        for table in tables:
            await connection.execute("SELECT compress_chunk(c) FROM show_chunks($1::regclass) c", table)
        with pytest.raises(RuntimeError, match="offline upgrade"):
            await setup(isolated)
        for table in tables:
            assert await connection.fetch(f'SELECT * FROM "{table}"') == original[table]
        await setup(isolated, prepare_legacy=True)
        for table in tables:
            assert await connection.fetch(f'SELECT * FROM "{table}"') == original[table]
        await connection.execute("INSERT INTO price_ticks(time,symbol,source,price,quantity) VALUES(NOW(),'ETH','binance',3000,1)")
        await setup(isolated)
        assert await connection.fetchval("SELECT count(*) FROM price_ticks WHERE symbol='ETH'") == 1
        assert await connection.fetchval("SELECT max(version) FROM schema_migrations") == 2
        assert await connection.fetchval("SELECT count(*) FROM pg_constraint WHERE conname LIKE '%_asset_fk' AND convalidated") >= 3
    finally:
        if connection:
            await connection.close()
        # Name is generated locally and checked before this destructive cleanup.
        if database.startswith("crosstick_test_") and len(database) == 47:
            await admin.execute(f'DROP DATABASE IF EXISTS "{database}"')
        await admin.close()
