"""Explicitly labelled, deterministic synthetic market data for offline demonstrations."""

import asyncio
import math

from crypto.domain import SOURCES, compare_prices, epoch_ms, iso_time, normalize_event
from crypto.assets import ASSETS


def synthetic_prices(timestamp_ms: int, symbol: str = "BTC") -> tuple[float, float]:
    t = timestamp_ms / 1000 + {"BTC": 0, "ETH": 67, "SOL": 143}[symbol]
    base = ASSETS[symbol].demo_base
    reference = base * (1 + math.sin(t / 500) * 0.002675 + math.sin(t / 81) * 0.000875 + math.sin(t / 13) * 0.000072)
    pulse = math.exp(-(((t % 780) - 75) / 12) ** 2) * 0.0062
    premium = 0.00045 + 0.00065 * math.sin(t / 170) + 0.00018 * math.sin(t / 19) + pulse
    return round(reference * (1 + premium), 2), round(reference, 2)


def synthetic_raw(source: str, timestamp_ms: int, extra_premium: float = 0, symbol: str = "BTC") -> dict:
    asset = ASSETS[symbol]
    a, b = synthetic_prices(timestamp_ms, symbol)
    price = a * (1 + extra_premium) if source == "binance" else b
    quantity = round(0.002 + abs(math.sin(timestamp_ms / 1700)) * 0.08, 6)
    if source == "binance":
        return {"e": "trade", "s": asset.binance_symbol, "p": f"{price:.2f}", "q": str(quantity),
                "T": timestamp_ms, "t": timestamp_ms}
    return {"type": "match", "product_id": asset.coinbase_product, "price": f"{price:.2f}",
            "size": str(quantity), "time": iso_time(timestamp_ms), "trade_id": timestamp_ms}


class DemoEngine:
    def __init__(self, service):
        self.service = service
        self.paused: set[tuple[str, str]] = set()
        self.spike_until: dict[str, int] = {}
        self._last_prune = 0

    def status(self, symbol: str = "BTC") -> dict:
        return {"paused_sources": sorted(source for asset, source in self.paused if asset == symbol), "spike_active": epoch_ms() < self.spike_until.get(symbol, 0)}

    def scenario(self, action: str, source: str = "coinbase", symbol: str = "BTC"):
        if action == "spike":
            self.spike_until[symbol] = epoch_ms() + 8000
        elif action == "pause":
            self.paused.add((symbol, source))
        elif action == "resume":
            self.paused.discard((symbol, source))

    async def seed_history(self):
        if not self.service.settings.demo_seed_history:
            return
        now = epoch_ms()
        for symbol in self.service.settings.enabled_symbols:
            if await self.service.history.has_symbol(symbol):
                continue
            for ts in range(now - 3_600_000, now - 5000, 5000):
                latest = {}
                for source in SOURCES:
                    tick = normalize_event(source, synthetic_raw(source, ts, symbol=symbol), now_ms=ts)
                    latest[source] = tick
                    await self.service.history.write_tick(tick)
                comparison = compare_prices(latest, now_ms=ts, event_id=f"seed:{symbol}:{ts}")
                await self.service.history.write_comparison(comparison)

    async def run(self):
        while True:
            now = epoch_ms()
            for symbol in self.service.settings.enabled_symbols:
                for source in SOURCES:
                    if (symbol, source) in self.paused:
                        continue
                    raw = synthetic_raw(source, now, 0.008 if now < self.spike_until.get(symbol, 0) else 0, symbol)
                    tick = normalize_event(source, raw, now_ms=now)
                    await self.service.process_demo_tick(tick)
            if now - self._last_prune > 3_600_000:
                await self.service.history.prune()
                self._last_prune = now
            await asyncio.sleep(self.service.settings.demo_interval_seconds)
