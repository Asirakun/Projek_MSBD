"""Opt in with RUN_TIMESCALE_TESTS=1; creates and removes its own database only."""

import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

from crypto.config import Settings, get_settings
from crypto.history import PostgresHistory
from db.setup import setup

pytestmark = pytest.mark.skipif(os.environ.get("RUN_TIMESCALE_TESTS") != "1", reason="Requires a real TimescaleDB and CREATEDB permission")


@pytest.fixture
async def isolated_timescale():
    settings = get_settings()
    database = "crosstick_test_" + uuid.uuid4().hex
    parts = urlsplit(settings.timescale_dsn)
    isolated = Settings(_env_file=None, timescale_dsn=urlunsplit(parts._replace(path="/" + database)))
    admin = await asyncpg.connect(settings.timescale_dsn)
    connection = None
    try:
        await admin.execute(f'CREATE DATABASE "{database}"')
        connection = await asyncpg.connect(isolated.timescale_dsn)
        yield isolated, connection
    finally:
        if connection:
            await connection.close()
        # Name is generated locally and checked before this destructive cleanup.
        if database.startswith("crosstick_test_") and len(database) == 47:
            await admin.execute(f'DROP DATABASE IF EXISTS "{database}"')
        await admin.close()


async def test_compressed_phase1_data_survives_upgrade_and_repeated_setup(isolated_timescale):
    isolated, connection = isolated_timescale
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
    assert await connection.fetchval("SELECT max(version) FROM schema_migrations") == 4
    assert await connection.fetchval("SELECT count(*) FROM pg_constraint WHERE conname LIKE '%_asset_fk' AND convalidated") >= 3


async def test_rollups_keep_exact_start_weighted_values_and_live_tail(isolated_timescale, monkeypatch):
    settings, connection = isolated_timescale
    db = Path(__file__).resolve().parents[2] / "db"
    for path in (db / "timescale_schema.sql", db / "migrations/002_multi_asset.sql"):
        await connection.execute(path.read_text(encoding="utf-8"))
    start = await connection.fetchval("SELECT time_bucket(INTERVAL '2 minutes', NOW() - INTERVAL '6 minutes')")
    expected_start = int(start.timestamp() * 1000)
    cutoff = start + timedelta(seconds=2)

    class WindowClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return (cutoff + timedelta(minutes=10)).astimezone(tz)

    monkeypatch.setattr("crypto.history.datetime", WindowClock)
    await connection.executemany("""
        INSERT INTO price_ticks(time,symbol,source,price,quantity)
        VALUES($1, $2, $3, $4, $5)
    """, [
        (start + timedelta(seconds=second), symbol, source, price, quantity)
        for second, symbol, source, price, quantity in [
            (1, "BTC", "binance", 50, 8),
            (3, "BTC", "binance", 100, 1),
            (6, "BTC", "binance", 120, 2),
            (7, "BTC", "binance", 130, 1),
            (11, "BTC", "binance", 90, 4),
            (8, "BTC", "coinbase", 104, 1),
            (4, "ETH", "binance", 300, 1),
        ]
    ])
    await connection.executemany("""
        INSERT INTO price_comparisons(time,event_id,symbol,price_a,price_b,diff,diff_pct,status)
        VALUES($1, $2, 'BTC', $3, 100, $4, $4, $5)
    """, [
        (start + timedelta(seconds=second), str(second), price, diff, status)
        for second, price, diff, status in [
            (1, 110, 10, "fresh"),
            (3, 101, 1, "fresh"),
            (6, 97, -3, "fresh"),
            (7, 102.5, 2.5, "fresh"),
            (8, None, None, "stale"),
        ]
    ])
    await setup(settings)
    await connection.execute("""
        INSERT INTO price_ticks(time,symbol,source,price,quantity) VALUES(NOW(),'BTC','binance',115,2)
    """)
    history = PostgresHistory(settings.timescale_dsn)
    try:
        await history.start()
        assert history._rollups_ready
        prices = await history.ticks(10, 120, "BTC")
        candle, coinbase, tail = prices
        assert candle == {
            "timestamp": expected_start, "source": "binance", "price": 110,
            "quantity": 8, "samples": 4, "open": 100, "high": 130, "low": 90, "close": 90,
        }
        assert coinbase["source"] == "coinbase" and coinbase["price"] == 104
        assert tail["timestamp"] > expected_start and tail["open"] == tail["close"] == 115
        spread, = await history.comparisons(10, 120, "BTC")
        assert spread["samples"] == 3 and spread["diff_pct"] == pytest.approx(0.5 / 3)
        assert spread["max_abs_diff_pct"] == 3
        assert (await history.ticks(10, 7, "ETH"))[0]["open"] == 300
        starts = await history.binance_window_starts(("BTC", "ETH", "SOL"), int(cutoff.timestamp() * 1000))
        assert {symbol: row["price"] for symbol, row in starts.items()} == {"BTC": 100, "ETH": 300}
    finally:
        await history.close()
