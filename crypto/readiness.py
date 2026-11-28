"""A successful HTTP response alone is not evidence that the live pipeline works."""

import asyncio
import time

from aiokafka.admin import AIOKafkaAdminClient

from crypto.domain import SOURCES, epoch_ms
from crypto.kafka import TOPICS


async def broker_ready(settings):
    client = AIOKafkaAdminClient(bootstrap_servers=settings.kafka_bootstrap_servers, request_timeout_ms=2000)
    try:
        async with asyncio.timeout(3):
            await client.start()
            return set(TOPICS).issubset(set(await client.list_topics()))
    except Exception:
        return False
    finally:
        await client.close()


class Readiness:
    def __init__(self, service):
        self.service = service
        self._lock = asyncio.Lock()
        self._cached = None
        self._checked = 0

    async def check(self):
        async with self._lock:
            if self._cached is not None and time.monotonic() - self._checked < 2:
                return self._cached
            result = await self._inspect()
            self._cached, self._checked = result, time.monotonic()
            return result

    async def _inspect(self):
        service = self.service
        settings = service.settings
        result = {"status": "not_ready", "mode": settings.app_mode,
                  "simulated": settings.simulated, "services": {}, "assets": {},
                  "server_timestamp": epoch_ms()}
        if settings.simulated:
            result["reason"] = "real_exchange_data_required"
            return result

        async def bounded(coro):
            try:
                async with asyncio.timeout(3):
                    return await coro
            except Exception:
                return False

        cache, db, kafka = await asyncio.gather(
            bounded(service.state.health()), bounded(service.history.health()), bounded(broker_ready(settings)),
        )
        result["services"] = {"latest_state": "up" if cache else "down",
                              "history": "up" if db else "down", "kafka": "up" if kafka else "down"}
        for symbol in settings.enabled_symbols:
            item = {"sources": {}, "history": False}
            try:
                async with asyncio.timeout(3):
                    latest = await service.state.get_latest(symbol)
                    now = epoch_ms()
                    for source in SOURCES:
                        tick = latest.get(source)
                        age = now - tick.source_timestamp if tick else None
                        # Readiness checks ingestion availability. The comparison itself still
                        # enforces its separate 1s freshness limit, including during quiet markets.
                        item["sources"][source] = {"age_ms": age, "up": age is not None and -settings.stale_threshold_ms <= age < 30_000}
                    if db:
                        item["history"] = await service.history.ingestion_ready(symbol)
            except Exception:
                item["error"] = "data_unavailable"
            item["ready"] = item["history"] and len(item["sources"]) == len(SOURCES) and all(s["up"] for s in item["sources"].values())
            result["assets"][symbol] = item
        if cache and db and kafka and all(a["ready"] for a in result["assets"].values()):
            result["status"] = "ready"
        return result
