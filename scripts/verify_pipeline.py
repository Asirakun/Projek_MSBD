"""Release check: actual Kafka events must reach Redis, TimescaleDB and the API."""

import argparse
import asyncio
import json
from datetime import UTC, datetime

import asyncpg
import httpx
from aiokafka import AIOKafkaConsumer

from crypto.config import get_settings
from crypto.domain import Tick, epoch_ms
from crypto.state import RedisState


async def verify(base_url, timeout=60):
    settings = get_settings()
    report = {"passed": False, "simulated": None, "checks": {}, "assets": {}}
    state = RedisState(settings.redis_url, settings.discrepancy_threshold)
    connection = None
    consumer = None
    try:
        async with asyncio.timeout(timeout):
            async with httpx.AsyncClient(base_url=base_url, timeout=15) as client:
                response = await client.get("/api/prices/latest")
                response.raise_for_status()
                snapshot = response.json()
                report["simulated"] = snapshot["simulated"]
                if snapshot["mode"] != "live" or snapshot["simulated"]:
                    report["error"] = "Real live data required; demo and simulated pipeline cannot pass."
                    return report
                response = await client.get("/api/assets")
                response.raise_for_status()
                symbols = [a["symbol"] for a in response.json()["assets"]]
                ready = await client.get("/health/ready")
                report["checks"]["readiness"] = ready.status_code == 200 and ready.json()["status"] == "ready"
                if not report["checks"]["readiness"]:
                    report["readiness"] = ready.json()
                await state.redis.ping()
                connection = await asyncpg.connect(settings.timescale_dsn, timeout=5)
                report["checks"]["timescaledb"] = bool(await connection.fetchval("SELECT extversion FROM pg_extension WHERE extname='timescaledb'"))
                hypertables = await connection.fetch("SELECT hypertable_name FROM timescaledb_information.hypertables")
                report["checks"]["hypertables"] = {"price_ticks", "price_comparisons", "discrepancy_alerts"}.issubset({r["hypertable_name"] for r in hypertables})
                version = await connection.fetchval("SELECT max(version) FROM schema_migrations")
                report["checks"]["schema_v2"] = version >= 2
                jobs = await connection.fetch("SELECT hypertable_name,proc_name FROM timescaledb_information.jobs WHERE proc_name IN ('policy_retention','policy_compression')")
                report["checks"]["retention_and_compression"] = all(
                    {(r["hypertable_name"], r["proc_name"]) for r in jobs}.issuperset({(table, policy)})
                    for table in ("price_ticks", "price_comparisons", "discrepancy_alerts")
                    for policy in ("policy_retention", "policy_compression")
                )
                # Manual assignment with no group leaves no verification consumer offsets.
                consumer = AIOKafkaConsumer("prices.normalized", bootstrap_servers=settings.kafka_bootstrap_servers,
                    group_id=None, enable_auto_commit=False, auto_offset_reset="latest", request_timeout_ms=5000)
                await consumer.start()
                seen = {}
                while len(seen) < len(symbols) * 2:
                    record = await consumer.getone()
                    tick = Tick.model_validate_json(record.value)
                    age = epoch_ms() - tick.source_timestamp
                    if tick.symbol in symbols and -settings.stale_threshold_ms <= age < 5000:
                        seen.setdefault((tick.symbol, tick.source), tick)
                report["checks"]["kafka_all_pairs"] = True
                for symbol in symbols:
                    item = {"sources": {}}
                    for source in ("binance", "coinbase"):
                        tick = seen[symbol, source]
                        stamp = datetime.fromtimestamp(tick.source_timestamp / 1000, UTC)
                        # Allow historian lag, then compare the exact Kafka timestamp and price.
                        row = None
                        for _ in range(30):
                            row = await connection.fetchrow("SELECT price FROM price_ticks WHERE time=$1 AND symbol=$2 AND source=$3", stamp, symbol, source)
                            if row:
                                break
                            await asyncio.sleep(.2)
                        cached = (await state.get_latest(symbol)).get(source)
                        ttl = await state.redis.ttl(f"price:{source}:{symbol}")
                        item["sources"][source] = {
                            "kafka_to_timescale": row is not None and row["price"] == tick.normalized_price_usd,
                            "redis_advanced": cached is not None and cached.source_timestamp >= tick.source_timestamp,
                            "redis_ttl": 0 < ttl <= 60,
                        }
                    price_history = await client.get("/api/prices/history", params={"symbol": symbol, "minutes": 5})
                    price_history.raise_for_status()
                    comparison_history = await client.get("/api/comparison/history", params={"symbol": symbol, "minutes": 5})
                    comparison_history.raise_for_status()
                    item["price_history"] = {p["source"] for p in price_history.json()["points"]} == {"binance", "coinbase"}
                    item["comparison_history"] = bool(comparison_history.json()["points"])
                    item["passed"] = item["price_history"] and item["comparison_history"] and all(all(pair.values()) for pair in item["sources"].values())
                    report["assets"][symbol] = item
                report["passed"] = all(report["checks"].values()) and all(item["passed"] for item in report["assets"].values())
    except TimeoutError:
        report["error"] = "Verification timed out before the complete data path was observed."
    except Exception as exc:
        # Connection messages can contain DSNs; report only the class, never credentials.
        report["error"] = type(exc).__name__
    finally:
        if consumer:
            await consumer.stop()
        if connection:
            await connection.close()
        await state.close()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=int, choices=range(10, 181), default=60, metavar="10..180")
    args = parser.parse_args()
    report = asyncio.run(verify(args.base_url, args.timeout))
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
