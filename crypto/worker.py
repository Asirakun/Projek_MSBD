"""Entrypoints for independent Kafka producers and consumers."""

import argparse
import asyncio
import json
import logging
import os
import random

import websockets
from prometheus_client import start_http_server

from crypto.config import get_settings
from crypto.assets import ASSETS, resolve_product
from crypto.demo import synthetic_raw
from crypto.domain import (
    Alert, Comparison, Tick, compare_prices, epoch_ms, iso_time, make_alert, normalize_event,
)
from crypto.history import PostgresHistory
from crypto.kafka import consume, initialize_topics, make_producer
from crypto.observability import (
    ALERTS, CONNECTION, ERRORS, LATENCY, REJECTED, TICKS, configure_logging,
)
from crypto.service import MarketService
from crypto.state import RedisState

log = logging.getLogger("worker")


async def exchange_producer(source: str, settings):
    producer = make_producer(settings)

    async def send(raw: dict):
        ingested_at = iso_time()
        # Await broker acknowledgement before releasing the in-memory event.
        delay = 0.5
        while True:
            try:
                await producer.send_and_wait(f"prices.{source}", {
                    "source": source, "ingested_at": ingested_at, "data": raw,
                }, key=resolve_product(source, raw.get("s") if source == "binance" else raw.get("product_id")).encode())
                TICKS.labels("producer", source).inc()
                return
            except asyncio.CancelledError:
                raise
            except Exception:
                ERRORS.labels(f"producer-{source}").inc()
                log.exception("Kafka unavailable; retaining current %s event", source)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 10)

    try:
        await producer.start()
        if settings.data_source == "simulated":
            CONNECTION.labels(source).set(1)
            log.info("Using SIMULATED %s data through the full Kafka pipeline", source)
            while True:
                for symbol in settings.enabled_symbols:
                    await send(synthetic_raw(source, epoch_ms(), symbol=symbol))
                await asyncio.sleep(settings.demo_interval_seconds)
        delay = 0.5
        while True:
            url = settings.binance_ws_url if source == "binance" else settings.coinbase_ws_url
            try:
                async with websockets.connect(
                    url, open_timeout=10, ping_interval=20, ping_timeout=20,
                    close_timeout=5, max_queue=256,
                ) as socket:
                    CONNECTION.labels(source).set(1)
                    if source == "binance":
                        await socket.send(json.dumps({"method": "SUBSCRIBE", "params": [
                            ASSETS[symbol].binance_symbol.lower() + "@trade" for symbol in settings.enabled_symbols
                        ], "id": 2}))
                    else:
                        await socket.send(json.dumps({
                            "type": "subscribe", "product_ids": [ASSETS[symbol].coinbase_product for symbol in settings.enabled_symbols],
                            "channels": ["matches", "heartbeat"],
                        }))
                    log.info("Connected to %s WebSocket", source)
                    while True:
                        raw = json.loads(await asyncio.wait_for(socket.recv(), timeout=35))
                        raw = raw.get("data", raw)
                        if raw.get("type") == "error" or raw.get("e") == "serverShutdown":
                            raise ConnectionError(f"{source} feed error: {raw}")
                        expected = raw.get("e") == "trade" if source == "binance" else raw.get("type") == "match"
                        # Ignore Coinbase's last_match snapshot and heartbeats as price events.
                        if not expected:
                            continue
                        delay = 0.5
                        await send(raw)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                CONNECTION.labels(source).set(0)
                ERRORS.labels(f"producer-{source}").inc()
                log.warning("%s disconnected: %s; reconnect in %.1fs", source, exc, delay)
                # Every reconnect attempt starts in under five seconds, with bounded jitter.
                await asyncio.sleep(delay + random.uniform(0, 0.2))
                delay = min(delay * 2, 4)
    finally:
        CONNECTION.labels(source).set(0)
        await producer.stop()


async def normalizer(settings):
    producer = make_producer(settings)
    state = RedisState(settings.redis_url, settings.discrepancy_threshold)
    try:
        await producer.start()
        await state.start()

        async def handle(payload, record):
            source = record.topic.rsplit(".", 1)[-1]
            tick = normalize_event(source, payload["data"], ingested_at=payload["ingested_at"])
            if tick.symbol not in settings.enabled_symbols:
                return
            asset_key = "" if tick.symbol == "BTC" else f"{tick.symbol}:"
            key = f"normalizer:seen:{source}:{asset_key}{tick.source_timestamp}"
            if await state.redis.exists(key):
                REJECTED.labels("duplicate").inc()
                return
            await producer.send_and_wait("prices.normalized", tick.model_dump(), key=tick.symbol.encode())
            # Mark AFTER publish: a crash may duplicate a normalized event, never lose it.
            await state.redis.set(key, "1", ex=120)
            TICKS.labels("normalizer", source).inc()

        await consume(settings, "normalizer", ["prices.binance", "prices.coinbase"], handle, producer)
    finally:
        await producer.stop()
        await state.close()


async def comparator(settings):
    state = RedisState(settings.redis_url, settings.discrepancy_threshold)
    producer = make_producer(settings)
    watchdog_task = None
    try:
        await producer.start()
        await state.start()
        service = MarketService(settings, state, None)

        async def watchdog():
            while True:
                await asyncio.sleep(0.5)
                try:
                    for symbol in settings.enabled_symbols:
                        latest = await state.get_latest(symbol)
                        result = compare_prices(latest, threshold=await state.get_threshold(symbol),
                                                stale_ms=settings.stale_threshold_ms, symbol=symbol)
                        if result.status != "fresh":
                            await state.save_comparison(result)
                            await state.publish("channel:prices", await service.snapshot(symbol))
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("Freshness watchdog unavailable; will retry")
                    ERRORS.labels("comparator-watchdog").inc()

        watchdog_task = asyncio.create_task(watchdog())

        async def handle(payload, record):
            tick = Tick.model_validate(payload)
            if not await state.put_tick(tick):
                REJECTED.labels("out_of_order").inc()
                return
            threshold = await state.get_threshold(tick.symbol)
            prefix = "" if tick.symbol == "BTC" else f"{tick.symbol}:"
            event_id = f"{prefix}{tick.source}:{tick.source_timestamp}"
            result = compare_prices(
                await state.get_latest(tick.symbol), threshold=threshold,
                stale_ms=settings.stale_threshold_ms, event_id=event_id,
            )
            # Stable history time + ID makes replay idempotent in the hypertable.
            result = result.model_copy(update={"time": iso_time(tick.source_timestamp), "timestamp": tick.source_timestamp})
            await producer.send_and_wait("comparisons.btc", result.model_dump(), key=tick.symbol.encode())
            if result.threshold_exceeded and await state.claim_alert(
                event_id, epoch_ms(), settings.alert_cooldown_seconds, tick.symbol
            ):
                alert = make_alert(result, threshold)
                await producer.send_and_wait("alerts.discrepancy", alert.model_dump(), key=tick.symbol.encode())
                await state.save_alert(alert)
                await state.publish("channel:alerts", alert.model_dump())
                ALERTS.inc()
            await state.save_comparison(result)
            await state.publish("channel:prices", await service.snapshot(tick.symbol))
            TICKS.labels("comparator", tick.source).inc()
            LATENCY.observe(max(0, epoch_ms() - tick.source_timestamp) / 1000)

        await consume(settings, "comparator", ["prices.normalized"], handle, producer)
    finally:
        if watchdog_task:
            watchdog_task.cancel()
            await asyncio.gather(watchdog_task, return_exceptions=True)
        await producer.stop()
        await state.close()


async def historian(settings):
    history = PostgresHistory(settings.timescale_dsn, settings.retention_days)
    producer = make_producer(settings)
    try:
        await producer.start()
        await history.start()

        async def handle(payload, record):
            if record.topic == "prices.normalized":
                tick = Tick.model_validate(payload)
                await history.write_tick(tick)
                TICKS.labels("historian", tick.source).inc()
            elif record.topic == "comparisons.btc":
                await history.write_comparison(Comparison.model_validate(payload))
            else:
                await history.write_alert(Alert.model_validate(payload))

        await consume(settings, "historian", ["prices.normalized", "comparisons.btc", "alerts.discrepancy"], handle, producer)
    finally:
        await producer.stop()
        await history.close()


async def run(component: str):
    settings = get_settings()
    configure_logging(settings.log_level)
    port = int(os.environ.get("METRICS_PORT", "0"))
    if port:
        start_http_server(port, addr="0.0.0.0")
    delay = 1
    while True:
        try:
            if component == "init":
                await initialize_topics(settings)
                return
            if component in {"binance", "coinbase"}:
                await exchange_producer(component, settings)
            else:
                await {"normalizer": normalizer, "comparator": comparator, "historian": historian}[component](settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            ERRORS.labels(component).inc()
            log.exception("%s unavailable; restarting in %ss", component, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 10)


def main(component: str | None = None):
    if component is None:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("component", choices=["init", "binance", "coinbase", "normalizer", "comparator", "historian"])
        component = parser.parse_args().component
    try:
        asyncio.run(run(component))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
