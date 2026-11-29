"""Latest state / pub-sub adapters. Redis keys follow the PRD."""

import asyncio
import json
from collections import deque
from contextlib import asynccontextmanager

from redis.asyncio import Redis

from crypto.domain import Alert, Comparison, Tick, epoch_ms


class MemoryState:
    def __init__(self, threshold: float):
        self.latest: dict[str, dict[str, Tick]] = {}
        self.threshold = threshold
        self.alerts: dict[str, deque] = {}
        self.subscribers: set[asyncio.Queue] = set()
        self.last_alert_ms = 0
        self.last_alert_id = ""
        self.thresholds: dict[str, float] = {}
        self.cooldowns: dict[str, tuple[str, int]] = {}
        self.processed = 0
        self.started_at = epoch_ms()
        self.latencies: deque[float] = deque(maxlen=1000)
        self.arrivals: deque[int] = deque(maxlen=50_000)

    async def start(self):
        pass

    async def close(self):
        pass

    async def put_tick(self, tick: Tick) -> bool:
        latest = self.latest.setdefault(tick.symbol, {})
        old = latest.get(tick.source)
        if old and old.source_timestamp > tick.source_timestamp:
            return False
        if old and old.source_timestamp == tick.source_timestamp:
            return True
        latest[tick.source] = tick
        self.processed += 1
        now = epoch_ms()
        self.latencies.append(max(0, now - tick.source_timestamp))
        self.arrivals.append(now)
        return True

    async def get_latest(self, symbol: str = "BTC") -> dict[str, Tick]:
        return {
            source: tick
            for source, tick in self.latest.get(symbol, {}).items()
            if epoch_ms() - tick.source_timestamp < 60_000
        }

    async def get_latest_binance(self, symbols: tuple[str, ...]) -> dict[str, Tick]:
        ticks = {}
        for symbol in symbols:
            tick = (await self.get_latest(symbol)).get("binance")
            if tick is not None:
                ticks[symbol] = tick
        return ticks

    async def get_threshold(self, symbol: str = "BTC") -> float:
        return self.thresholds.get(symbol, self.threshold)

    async def set_threshold(self, threshold: float, symbol: str = "BTC"):
        self.thresholds[symbol] = threshold

    async def save_comparison(self, comparison: Comparison):
        self.comparison = comparison

    async def claim_alert(self, event_id: str, now_ms: int, cooldown: int, symbol: str = "BTC") -> bool:
        previous_id, previous_ms = self.cooldowns.get(symbol, ("", 0))
        if previous_id == event_id:
            return True
        if now_ms - previous_ms < cooldown * 1000:
            return False
        self.cooldowns[symbol] = (event_id, now_ms)
        return True

    async def save_alert(self, alert: Alert):
        alerts = self.alerts.setdefault(alert.symbol, deque(maxlen=10))
        if not any(a["id"] == alert.id for a in alerts):
            alerts.appendleft(alert.model_dump())

    async def get_alerts(self, limit: int = 10, symbol: str = "BTC") -> list[dict]:
        cutoff = epoch_ms() - 3_600_000
        return [a for a in self.alerts.get(symbol, ()) if a["timestamp"] >= cutoff][:limit]

    async def publish(self, channel: str, payload: dict):
        event = {"channel": channel, "data": payload}
        for queue in tuple(self.subscribers):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)

    @asynccontextmanager
    async def subscribe(self):
        queue = asyncio.Queue(maxsize=32)
        self.subscribers.add(queue)
        try:
            yield queue
        finally:
            self.subscribers.discard(queue)

    async def diagnostics(self) -> dict:
        latencies = sorted(self.latencies)
        now = epoch_ms()
        while self.arrivals and self.arrivals[0] <= now - 5000:
            self.arrivals.popleft()
        duration = max(1, min(5, (now - self.started_at) / 1000))
        return {
            "events_processed": self.processed,
            "events_per_second": round(len(self.arrivals) / duration, 1),
            "latency_p95_ms": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]
            if latencies else 0,
        }

    async def health(self) -> bool:
        return True


class RedisState:
    def __init__(self, url: str, threshold: float):
        self.redis = Redis.from_url(
            url, decode_responses=True, socket_timeout=3, socket_connect_timeout=3,
            health_check_interval=15,
        )
        self.default_threshold = threshold

    async def start(self):
        await self.redis.ping()
        await self.redis.set("settings:threshold", self.default_threshold, nx=True)

    async def close(self):
        await self.redis.aclose()

    async def put_tick(self, tick: Tick) -> bool:
        # Atomic timestamp guard prevents late events from rolling the cache backwards.
        script = """
        local previous = redis.call('GET', KEYS[2])
        if previous and tonumber(previous) > tonumber(ARGV[2]) then return 0 end
        if previous and tonumber(previous) == tonumber(ARGV[2]) then return 1 end
        redis.call('SET', KEYS[1], ARGV[1], 'EX', 60)
        redis.call('SET', KEYS[2], ARGV[2], 'EX', 60)
        redis.call('SET', KEYS[3], ARGV[3], 'EX', 60)
        redis.call('INCR', 'metrics:events')
        redis.call('LPUSH', 'metrics:latency', ARGV[4])
        redis.call('LTRIM', 'metrics:latency', 0, 999)
        redis.call('SETNX', 'metrics:started', ARGV[5])
        local rate_key = 'metrics:rate:' .. tostring(math.floor(tonumber(ARGV[5]) / 1000))
        redis.call('INCR', rate_key)
        redis.call('EXPIRE', rate_key, 10)
        return 1
        """
        now = epoch_ms()
        prefix = f"price:{tick.source}:{tick.symbol}"
        return bool(await self.redis.eval(
            script, 3, prefix, f"{prefix}:ts", f"{prefix}:event",
            tick.normalized_price_usd, tick.source_timestamp,
            tick.model_dump_json(), max(0, now - tick.source_timestamp), now,
        ))

    async def get_latest(self, symbol: str = "BTC") -> dict[str, Tick]:
        values = await self.redis.mget(f"price:binance:{symbol}:event", f"price:coinbase:{symbol}:event")
        return {t.source: t for value in values if value for t in [Tick.model_validate_json(value)]}

    async def get_latest_binance(self, symbols: tuple[str, ...]) -> dict[str, Tick]:
        values = await self.redis.mget([f"price:binance:{symbol}:event" for symbol in symbols])
        return {symbol: Tick.model_validate_json(value) for symbol, value in zip(symbols, values) if value}

    async def get_threshold(self, symbol: str = "BTC") -> float:
        value = await self.redis.get("settings:threshold" if symbol == "BTC" else f"settings:threshold:{symbol}")
        return float(value) if value is not None else self.default_threshold

    async def set_threshold(self, threshold: float, symbol: str = "BTC"):
        await self.redis.set("settings:threshold" if symbol == "BTC" else f"settings:threshold:{symbol}", threshold)

    async def save_comparison(self, comparison: Comparison):
        fields = {k: str(v) if v is not None else "" for k, v in comparison.model_dump().items()}
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.hset(f"comparison:{comparison.symbol}:latest", mapping=fields)
            pipe.expire(f"comparison:{comparison.symbol}:latest", 60)
            await pipe.execute()

    async def claim_alert(self, event_id: str, now_ms: int, cooldown: int, symbol: str = "BTC") -> bool:
        script = """
        local existing = redis.call('GET', KEYS[1])
        if existing == ARGV[1] then return 1 end
        if existing then return 0 end
        redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
        return 1
        """
        return bool(await self.redis.eval(script, 1, f"alerts:{symbol}:cooldown", event_id, cooldown))

    async def save_alert(self, alert: Alert):
        script = """
        if redis.call('SET', KEYS[2], '1', 'NX', 'EX', 3600) then
          redis.call('LPUSH', KEYS[1], ARGV[1])
          redis.call('LTRIM', KEYS[1], 0, 9)
          redis.call('EXPIRE', KEYS[1], 3600)
        end
        return 1
        """
        await self.redis.eval(
            script, 2, f"alerts:{alert.symbol}:recent", f"alerts:seen:{alert.id}", alert.model_dump_json()
        )

    async def get_alerts(self, limit: int = 10, symbol: str = "BTC") -> list[dict]:
        rows = await self.redis.lrange(f"alerts:{symbol}:recent", 0, limit - 1)
        return [a for row in rows if (a := json.loads(row))["timestamp"] >= epoch_ms() - 3_600_000]

    async def publish(self, channel: str, payload: dict):
        await self.redis.publish(channel, json.dumps(payload, allow_nan=False))

    @asynccontextmanager
    async def subscribe(self):
        queue = asyncio.Queue(maxsize=32)
        pubsub = self.redis.pubsub()
        await pubsub.subscribe("channel:prices", "channel:alerts")

        async def listen():
            async for message in pubsub.listen():
                if message["type"] != "message":
                    continue
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait({"channel": message["channel"], "data": json.loads(message["data"])})

        task = asyncio.create_task(listen())
        try:
            yield queue
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await pubsub.aclose()

    async def diagnostics(self) -> dict:
        now = epoch_ms()
        second = now // 1000
        async with self.redis.pipeline(transaction=False) as pipe:
            pipe.get("metrics:events")
            pipe.get("metrics:started")
            pipe.lrange("metrics:latency", 0, 999)
            pipe.mget([f"metrics:rate:{second - offset}" for offset in range(5)])
            events, started, values, rates = await pipe.execute()
        latencies = sorted(float(v) for v in values)
        count = int(events or 0)
        duration = max(1, min(5, (now - int(started or now)) / 1000))
        return {
            "events_processed": count,
            "events_per_second": round(sum(int(value or 0) for value in rates) / duration, 1),
            "latency_p95_ms": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]
            if latencies else 0,
        }

    async def health(self) -> bool:
        try:
            return bool(await self.redis.ping())
        except Exception:
            return False
