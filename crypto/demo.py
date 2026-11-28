"""Explicitly labelled, deterministic synthetic market data for offline demonstrations."""

import asyncio
import math

from crypto.domain import SOURCES, compare_prices, epoch_ms, iso_time, normalize_event


def synthetic_prices(timestamp_ms: int) -> tuple[float, float]:
    t = timestamp_ms / 1000
    reference = 97_200 + math.sin(t / 500) * 260 + math.sin(t / 81) * 85 + math.sin(t / 13) * 7
    pulse = math.exp(-(((t % 780) - 75) / 12) ** 2) * 0.0062
    premium = 0.00045 + 0.00065 * math.sin(t / 170) + 0.00018 * math.sin(t / 19) + pulse
    return round(reference * (1 + premium), 2), round(reference, 2)


def synthetic_raw(source: str, timestamp_ms: int, extra_premium: float = 0) -> dict:
    a, b = synthetic_prices(timestamp_ms)
    price = a * (1 + extra_premium) if source == "binance" else b
    quantity = round(0.002 + abs(math.sin(timestamp_ms / 1700)) * 0.08, 6)
    if source == "binance":
        return {"e": "trade", "s": "BTCUSDT", "p": f"{price:.2f}", "q": str(quantity),
                "T": timestamp_ms, "t": timestamp_ms}
    return {"type": "match", "product_id": "BTC-USD", "price": f"{price:.2f}",
            "size": str(quantity), "time": iso_time(timestamp_ms), "trade_id": timestamp_ms}


class DemoEngine:
    def __init__(self, service):
        self.service = service
        self.paused: set[str] = set()
        self.spike_until = 0
        self._last_prune = 0

    def status(self) -> dict:
        return {"paused_sources": sorted(self.paused), "spike_active": epoch_ms() < self.spike_until}

    def scenario(self, action: str, source: str = "coinbase"):
        if action == "spike":
            self.spike_until = epoch_ms() + 8000
        elif action == "pause":
            self.paused.add(source)
        elif action == "resume":
            self.paused.discard(source)

    async def seed_history(self):
        if not self.service.settings.demo_seed_history:
            return
        counts = await self.service.history.counts()
        if counts.get("price_ticks", 0):
            return
        now = epoch_ms()
        for ts in range(now - 3_600_000, now - 5000, 5000):
            latest = {}
            for source in SOURCES:
                tick = normalize_event(source, synthetic_raw(source, ts), now_ms=ts)
                latest[source] = tick
                await self.service.history.write_tick(tick)
            comparison = compare_prices(latest, now_ms=ts, event_id=f"seed:{ts}")
            await self.service.history.write_comparison(comparison)

    async def run(self):
        while True:
            now = epoch_ms()
            for source in SOURCES:
                if source in self.paused:
                    continue
                raw = synthetic_raw(source, now, 0.008 if now < self.spike_until else 0)
                tick = normalize_event(source, raw, now_ms=now)
                await self.service.process_demo_tick(tick)
            if now - self._last_prune > 3_600_000:
                await self.service.history.prune()
                self._last_prune = now
            await asyncio.sleep(self.service.settings.demo_interval_seconds)
