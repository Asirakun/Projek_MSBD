import asyncio

from crypto.config import Settings
from crypto.domain import compare_prices, epoch_ms, make_alert
from crypto.history import SqliteHistory
from crypto.service import MarketService
from crypto.state import MemoryState
from tests.test_domain import tick


async def test_market_overview_uses_first_binance_tick_and_rejects_stale_quotes(monkeypatch):
    now = epoch_ms()
    clock = [now]
    monkeypatch.setattr("crypto.service.epoch_ms", lambda: clock[0])
    settings = Settings(_env_file=None, enabled_symbols=("BTC", "ETH", "SOL"))
    state = MemoryState(0.5)
    history = SqliteHistory(":memory:")
    await history.start()
    try:
        market = MarketService(settings, state, history)
        await history.write_tick(tick("binance", 90, now - 61_000))
        await history.write_tick(tick("coinbase", 50, now - 59_000))
        await history.write_tick(tick("binance", 100, now - 45_000))
        await history.write_tick(tick("binance", 105, now - 10_000))
        await state.put_tick(tick("binance", 110, now))
        await state.put_tick(tick("binance", 301, now - 2_000).model_copy(update={"symbol": "ETH"}))

        window_starts = history.binance_window_starts

        async def delayed_window_starts(symbols, cutoff_ms):
            rows = await window_starts(symbols, cutoff_ms)
            clock[0] += 2_000
            await state.put_tick(tick("binance", 114, clock[0]))
            return rows

        monkeypatch.setattr(history, "binance_window_starts", delayed_window_starts)
        btc, eth, sol = (await market.market_overview(1))["assets"]
        assert (btc["status"], btc["source_timestamp"], btc["start_timestamp"]) == ("fresh", clock[0], now - 45_000)
        assert abs(btc["change_pct"] - 14) < 1e-9
        assert (eth["status"], eth["price"], eth["change_pct"]) == ("stale", 301, None)
        assert (sol["status"], sol["price"], sol["change_pct"]) == ("waiting", None, None)
    finally:
        await history.close()


async def test_sqlite_idempotency_aggregation_and_restart(tmp_path):
    path = str(tmp_path / "history.db")
    history = SqliteHistory(path)
    await history.start()
    now = epoch_ms()
    a, b = tick("binance", 101_000, now), tick("coinbase", 100_000, now)
    comparison = compare_prices({"binance": a, "coinbase": b}, now_ms=now, event_id="stable")
    alert = make_alert(comparison, 0.5)
    for _ in range(2):
        await history.write_tick(a)
        await history.write_tick(b)
        await history.write_comparison(comparison)
        await history.write_alert(alert)
    assert await history.counts() == {"price_ticks": 2, "price_comparisons": 1, "discrepancy_alerts": 1}
    points = await history.comparisons()
    assert len(points) == 1 and points[0]["diff_pct"] == 1
    assert len(await history.ticks()) == 2
    await history.close()
    restored = SqliteHistory(path)
    await restored.start()
    assert (await restored.alerts())[0]["id"] == "stable"
    assert (await restored.counts())["price_ticks"] == 2
    await restored.close()


async def test_stale_records_do_not_pollute_aggregated_discrepancy():
    history = SqliteHistory(":memory:")
    await history.start()
    now = epoch_ms()
    stale = compare_prices({"binance": tick("binance", timestamp=now - 2000), "coinbase": tick("coinbase", timestamp=now)}, now_ms=now)
    await history.write_comparison(stale)
    assert await history.comparisons() == []
    assert (await history.counts())["price_comparisons"] == 1
    await history.close()


async def test_candles_use_time_order_and_keep_sources_and_assets_separate():
    history = SqliteHistory(":memory:")
    await history.start()
    start = (epoch_ms() // 60_000 - 1) * 60_000
    try:
        # Deliberately insert out of order; open/close must not be min/max or arrival order.
        for offset, price in [(4000, 105), (2000, 90), (1000, 100), (3000, 120)]:
            await history.write_tick(tick("binance", price, start + offset))
        await history.write_tick(tick("coinbase", 999, start + 1000))
        await history.write_tick(tick("binance", 222, start + 1000).model_copy(update={"symbol": "ETH"}))
        await history.write_tick(tick("binance", 110, start + 61_000))
        points = await history.ticks(5, 60, "BTC")
        candle = next(p for p in points if p["source"] == "binance" and p["timestamp"] == start)
        assert {k: candle[k] for k in ["open", "high", "low", "close"]} == {"open": 100, "high": 120, "low": 90, "close": 105}
        assert candle["price"] == 103.75 and candle["samples"] == 4
        assert candle["quantity"] == 0.04
        single = next(p for p in points if p["timestamp"] == start + 60_000)
        assert single["open"] == single["high"] == single["low"] == single["close"] == 110
        assert (await history.ticks(5, 60, "ETH"))[0]["open"] == 222
        assert await history.ticks(5, 60, "SOL") == []
    finally:
        await history.close()


async def test_local_retention_removes_expired_records():
    history = SqliteHistory(":memory:", retention_days=7)
    await history.start()
    await history.write_tick(tick("binance", timestamp=epoch_ms() - 8 * 86_400_000))
    await history.prune()
    assert (await history.counts())["price_ticks"] == 0
    await history.close()


async def test_latest_state_never_moves_backwards():
    state = MemoryState(0.5)
    now = epoch_ms()
    assert await state.put_tick(tick("binance", 100_100, now))
    assert not await state.put_tick(tick("binance", 99_000, now - 1))
    assert (await state.get_latest())["binance"].price == 100_100
    # An equal timestamp remains replayable if downstream Kafka publishing previously failed.
    assert await state.put_tick(tick("binance", 100_100, now))


async def test_cooldown_supports_safe_retries_and_blocks_other_events():
    state = MemoryState(0.5)
    assert await state.claim_alert("first", 100_000, 30)
    assert await state.claim_alert("first", 101_000, 30)
    assert not await state.claim_alert("second", 129_999, 30)
    assert await state.claim_alert("second", 130_000, 30)


async def test_pubsub_releases_subscriptions_and_bounds_slow_clients():
    state = MemoryState(0.5)
    async with state.subscribe() as queue:
        for index in range(100):
            await state.publish("channel:prices", {"index": index})
        assert queue.qsize() == 32
        assert (await asyncio.wait_for(queue.get(), 1))["data"]["index"] == 68
        assert len(state.subscribers) == 1
    assert not state.subscribers


async def test_throughput_drops_to_zero_when_events_stop(monkeypatch):
    clock = [100_000]
    monkeypatch.setattr("crypto.state.epoch_ms", lambda: clock[0])
    state = MemoryState(0.5)
    await state.put_tick(tick("binance", timestamp=clock[0]))
    assert (await state.diagnostics())["events_per_second"] > 0
    clock[0] += 6000
    diagnostics = await state.diagnostics()
    assert diagnostics["events_per_second"] == 0
    assert diagnostics["events_processed"] == 1
