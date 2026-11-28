"""Measure the LOCAL DEMO path; this is not a Kafka/Redis production benchmark."""

import asyncio
import json
import statistics
import tempfile
import time
from pathlib import Path

from crypto.config import Settings
from crypto.demo import DemoEngine, synthetic_raw
from crypto.domain import SOURCES, epoch_ms, normalize_event
from crypto.history import SqliteHistory
from crypto.service import MarketService
from crypto.state import MemoryState


async def main():
    Path(".data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="benchmark-", dir=".data") as directory:
        settings = Settings(_env_file=None, discrepancy_threshold=100)
        history = SqliteHistory(str(Path(directory) / "benchmark.db"))
        state = MemoryState(100)
        await history.start()
        service = MarketService(settings, state, history)
        try:
            await DemoEngine(service).seed_history()
            timings, previous = [], 0
            started = time.perf_counter()
            for _ in range(150):
                stamp = epoch_ms()
                while stamp <= previous:
                    await asyncio.sleep(0.001)
                    stamp = epoch_ms()
                previous = stamp
                for source in SOURCES:
                    tick = normalize_event(source, synthetic_raw(source, stamp), now_ms=stamp)
                    await service.process_demo_tick(tick)
                    timings.append(epoch_ms() - stamp)
            duration = time.perf_counter() - started
            query_times = []
            for _ in range(10):
                before = time.perf_counter()
                points = await history.comparisons(60, 5)
                query_times.append((time.perf_counter() - before) * 1000)
            result = {
                "mode": "local_demo_only", "events": 300,
                "events_per_second": round(300 / duration, 1),
                "processing_latency_p95_ms": sorted(timings)[int(len(timings) * .95)],
                "history_points": len(points),
                "history_query_median_ms": round(statistics.median(query_times), 2),
                "history_query_max_ms": round(max(query_times), 2),
                "note": "Synthetic data -> normalization -> in-memory state + SQLite. Excludes exchange network, Kafka, Redis, TimescaleDB and browser rendering.",
            }
            Path("artifacts").mkdir(exist_ok=True)
            Path("artifacts/benchmark-local.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
            print(json.dumps(result, indent=2))
        finally:
            await history.close()


if __name__ == "__main__":
    asyncio.run(main())
