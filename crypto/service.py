import asyncio

from crypto.config import Settings
from crypto.domain import SOURCES, Tick, compare_prices, epoch_ms, iso_time, make_alert
from crypto.observability import ALERTS, LATENCY, TICKS


class MarketService:
    def __init__(self, settings: Settings, state, history):
        self.settings, self.state, self.history = settings, state, history
        self.demo = None
        self._lock = asyncio.Lock()
        self._diagnostics: dict = {}
        self._diagnostics_at = 0

    async def process_demo_tick(self, tick: Tick):
        async with self._lock:
            await self.history.write_tick(tick)
            if not await self.state.put_tick(tick):
                return
            latest = await self.state.get_latest(tick.symbol)
            threshold = await self.state.get_threshold(tick.symbol)
            prefix = "" if tick.symbol == "BTC" else f"{tick.symbol}:"
            event_id = f"{prefix}{tick.source}:{tick.source_timestamp}"
            comparison = compare_prices(
                latest, threshold=threshold, stale_ms=self.settings.stale_threshold_ms,
                event_id=event_id,
                symbol=tick.symbol,
            ).model_copy(update={"time": iso_time(tick.source_timestamp), "timestamp": tick.source_timestamp})
            await self.state.save_comparison(comparison)
            await self.history.write_comparison(comparison)
            TICKS.labels("comparator", tick.source).inc()
            LATENCY.observe(max(0, epoch_ms() - tick.source_timestamp) / 1000)
            if comparison.threshold_exceeded and await self.state.claim_alert(
                event_id, epoch_ms(), self.settings.alert_cooldown_seconds, tick.symbol
            ):
                alert = make_alert(comparison, threshold)
                await self.history.write_alert(alert)
                await self.state.save_alert(alert)
                await self.state.publish("channel:alerts", alert.model_dump())
                ALERTS.inc()
            await self.state.publish("channel:prices", await self.snapshot(tick.symbol))

    async def market_overview(self, minutes: int) -> dict:
        symbols = self.settings.enabled_symbols
        starts = await self.history.binance_window_starts(symbols, epoch_ms() - minutes * 60_000)
        # Read the quote after SQL so its freshness isn't reduced by the history query.
        latest = await self.state.get_latest_binance(symbols)
        now = epoch_ms()
        assets = []
        for symbol in symbols:
            tick, start = latest.get(symbol), starts.get(symbol)
            price = tick.normalized_price_usd if tick else None
            change = None
            if tick is None:
                status = "waiting"
            elif abs(now - tick.source_timestamp) >= self.settings.stale_threshold_ms:
                status = "stale"
            elif not start or start["timestamp"] >= tick.source_timestamp:
                status = "waiting_history"
            else:
                status = "fresh"
                change = (price - start["price"]) / start["price"] * 100
            assets.append({
                "symbol": symbol, "price": price, "change_pct": change, "status": status,
                "start_timestamp": start["timestamp"] if start else None,
                "source_timestamp": tick.source_timestamp if tick else None,
            })
        return {"minutes": minutes, "source": "binance", "simulated": self.settings.simulated, "assets": assets}

    async def snapshot(self, symbol: str = "BTC") -> dict:
        now = epoch_ms()
        latest = await self.state.get_latest(symbol)
        threshold = await self.state.get_threshold(symbol)
        comparison = compare_prices(
            latest, threshold=threshold, stale_ms=self.settings.stale_threshold_ms, now_ms=now, symbol=symbol
        )
        prices = {}
        for source in SOURCES:
            tick = latest.get(source)
            age = max(0, now - tick.source_timestamp) if tick else None
            prices[source] = {
                **(tick.model_dump() if tick else {"source": source, "price": None}),
                "age_ms": age,
                "status": "fresh" if age is not None and age < self.settings.stale_threshold_ms else "stale",
            }
        if now - self._diagnostics_at > 1000:
            self._diagnostics = await self.state.diagnostics()
            self._diagnostics_at = now
        return {
            "type": "snapshot", "symbol": symbol, "mode": self.settings.app_mode,
            "simulated": self.settings.simulated,
            "server_timestamp": now, "threshold": threshold,
            "stale_threshold_ms": self.settings.stale_threshold_ms,
            "cooldown_seconds": self.settings.alert_cooldown_seconds,
            "prices": prices, "comparison": comparison.model_dump(),
            "alerts": await self.state.get_alerts(symbol=symbol), "metrics": self._diagnostics,
            "demo": self.demo.status(symbol) if self.demo else None,
        }
