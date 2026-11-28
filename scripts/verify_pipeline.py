"""Verify the real Kafka -> Redis/TimescaleDB stack after docker compose up."""

import asyncio
import json
import uuid

import asyncpg
import httpx
from aiokafka import AIOKafkaConsumer

from crypto.config import get_settings
from crypto.domain import Tick
from crypto.state import RedisState


async def main():
    settings = get_settings()
    checks = {"assets": {}}
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=10) as client:
        catalog = await client.get("/api/assets")
        catalog.raise_for_status()
        symbols = [asset["symbol"] for asset in catalog.json()["assets"]]
        for symbol in symbols:
            response = await client.get("/api/prices/latest", params={"symbol": symbol})
            response.raise_for_status()
            snapshot = response.json()
            if snapshot["mode"] != "live":
                raise RuntimeError("API is in local demo mode. Start the Docker pipeline first.")
            checks["api_mode"] = snapshot["mode"]
            checks["assets"][symbol] = {"fresh_comparison": snapshot["comparison"]["status"] == "fresh"}
    state = RedisState(settings.redis_url, settings.discrepancy_threshold)
    try:
        await state.redis.ping()
        for symbol in symbols:
            latest = await state.get_latest(symbol)
            checks["assets"][symbol]["redis_sources"] = sorted(latest)
            checks["assets"][symbol]["redis_comparison"] = bool(await state.redis.hgetall(f"comparison:{symbol}:latest"))
    finally:
        await state.close()
    connection = await asyncpg.connect(settings.timescale_dsn)
    try:
        for symbol in symbols:
            checks["assets"][symbol]["history_ticks"] = await connection.fetchval("SELECT count(*) FROM price_ticks WHERE symbol=$1 AND time > NOW()-INTERVAL '1 minute'", symbol)
            checks["assets"][symbol]["history_comparisons"] = await connection.fetchval("SELECT count(*) FROM price_comparisons WHERE symbol=$1 AND time > NOW()-INTERVAL '1 minute'", symbol)
    finally:
        await connection.close()
    consumer = AIOKafkaConsumer(
        "prices.normalized", bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=f"verification-{uuid.uuid4()}", enable_auto_commit=False, auto_offset_reset="latest",
    )
    try:
        await consumer.start()
        seen = set()
        async with asyncio.timeout(20):
            while len(seen) < len(symbols) * 2:
                record = await consumer.getone()
                tick = Tick.model_validate_json(record.value)
                if tick.symbol in symbols:
                    seen.add((tick.symbol, tick.source))
        checks["kafka_normalized_pairs"] = sorted([f"{symbol}:{source}" for symbol, source in seen])
    finally:
        await consumer.stop()
    checks["passed"] = all(
        asset["fresh_comparison"] and asset["redis_sources"] == ["binance", "coinbase"]
        and asset["redis_comparison"] and asset["history_ticks"] > 0 and asset["history_comparisons"] > 0
        for asset in checks["assets"].values()
    )
    print(json.dumps(checks, indent=2))
    return 0 if checks["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
