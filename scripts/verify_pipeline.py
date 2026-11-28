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
    checks = {}
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=10) as client:
        response = await client.get("/api/prices/latest")
        response.raise_for_status()
        snapshot = response.json()
        if snapshot["mode"] != "live":
            raise RuntimeError("API is in local demo mode. Start the Docker pipeline first.")
        checks["api_mode"] = snapshot["mode"]
        checks["fresh_comparison"] = snapshot["comparison"]["status"] == "fresh"
        checks["health"] = (await client.get("/health")).json()
    state = RedisState(settings.redis_url, settings.discrepancy_threshold)
    try:
        await state.start()
        latest = await state.get_latest()
        checks["redis_sources"] = sorted(latest)
        checks["redis_comparison"] = bool(await state.redis.hgetall("comparison:BTC:latest"))
    finally:
        await state.close()
    connection = await asyncpg.connect(settings.timescale_dsn)
    try:
        checks["history_ticks"] = await connection.fetchval("SELECT count(*) FROM price_ticks WHERE time > NOW()-INTERVAL '1 minute'")
        checks["history_comparisons"] = await connection.fetchval("SELECT count(*) FROM price_comparisons WHERE time > NOW()-INTERVAL '1 minute'")
    finally:
        await connection.close()
    consumer = AIOKafkaConsumer(
        "prices.normalized", bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=f"verification-{uuid.uuid4()}", enable_auto_commit=False, auto_offset_reset="latest",
    )
    try:
        await consumer.start()
        async with asyncio.timeout(20):
            record = await consumer.getone()
            tick = Tick.model_validate_json(record.value)
            checks["kafka_normalized_tick"] = {"source": tick.source, "symbol": tick.symbol}
    finally:
        await consumer.stop()
    checks["passed"] = all([
        checks["fresh_comparison"], checks["redis_sources"] == ["binance", "coinbase"],
        checks["redis_comparison"], checks["history_ticks"] > 0,
        checks["history_comparisons"] > 0,
    ])
    print(json.dumps(checks, indent=2))
    return 0 if checks["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
