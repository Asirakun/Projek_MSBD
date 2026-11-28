import json
import sqlite3

import pytest

from crypto.demo import synthetic_raw
from crypto.domain import compare_prices, epoch_ms, normalize_event
from crypto.history import SqliteHistory
from crypto.state import MemoryState


@pytest.mark.parametrize("symbol", ["BTC", "ETH", "SOL"])
@pytest.mark.parametrize("source", ["binance", "coinbase"])
def test_normalize_supported_asset_pairs(symbol, source):
    now = epoch_ms()
    tick = normalize_event(source, synthetic_raw(source, now, symbol=symbol), now_ms=now)
    assert tick.symbol == symbol and tick.price > 0


def test_different_coins_cannot_be_compared():
    now = epoch_ms()
    a = normalize_event("binance", synthetic_raw("binance", now, symbol="BTC"))
    b = normalize_event("coinbase", synthetic_raw("coinbase", now, symbol="ETH"))
    with pytest.raises(ValueError, match="different assets"):
        compare_prices({"binance": a, "coinbase": b})


async def test_same_timestamp_different_coins_are_independent():
    state = MemoryState(0.5)
    now = epoch_ms()
    for symbol in ("BTC", "ETH", "SOL"):
        for source in ("binance", "coinbase"):
            await state.put_tick(normalize_event(source, synthetic_raw(source, now, symbol=symbol)))
    for symbol in ("BTC", "ETH", "SOL"):
        latest = await state.get_latest(symbol)
        assert {tick.symbol for tick in latest.values()} == {symbol}
        assert len(latest) == 2
        assert await state.claim_alert(symbol, now, 30, symbol)
    await state.set_threshold(0.2, "ETH")
    assert await state.get_threshold("BTC") == 0.5
    assert await state.get_threshold("ETH") == 0.2


async def test_legacy_sqlite_is_backed_up_and_preserved(tmp_path):
    path = tmp_path / "legacy.db"
    now = epoch_ms()
    tick = normalize_event("binance", synthetic_raw("binance", now))
    legacy = sqlite3.connect(path)
    legacy.execute("CREATE TABLE price_ticks(timestamp INTEGER,source TEXT,price REAL,quantity REAL,payload TEXT,PRIMARY KEY(timestamp,source))")
    legacy.execute("INSERT INTO price_ticks VALUES(?,?,?,?,?)", (now, "binance", tick.price, tick.quantity, tick.model_dump_json()))
    legacy.commit()
    legacy.close()
    history = SqliteHistory(str(path))
    await history.start()
    assert len(await history.ticks(symbol="BTC")) == 1
    assert len(list(tmp_path.glob("legacy.db.phase1-backup-*"))) == 1
    for symbol in ("ETH", "SOL"):
        await history.write_tick(normalize_event("binance", synthetic_raw("binance", now, symbol=symbol)))
        assert len(await history.ticks(symbol=symbol)) == 1
    assert (await history.counts())["price_ticks"] == 3
    await history.close()
    reopened = SqliteHistory(str(path))
    await reopened.start()
    assert (await reopened.counts())["price_ticks"] == 3
    assert len(list(tmp_path.glob("legacy.db.phase1-backup-*"))) == 1
    await reopened.close()


@pytest.mark.parametrize("symbol", ["BTC", "ETH", "SOL"])
def test_api_snapshot_and_history_are_asset_scoped(client, symbol):
    with client.websocket_connect(f"/ws/prices?symbol={symbol}") as socket:
        for _ in range(30):
            payload = socket.receive_json()
            assert payload["symbol"] == symbol
            if payload["comparison"]["status"] == "fresh":
                break
        else:
            raise AssertionError("No fresh pair")
    response = client.get(f"/api/prices/latest?symbol={symbol}").json()
    assert response["comparison"]["symbol"] == symbol
    assert all(tick["symbol"] == symbol for tick in response["prices"].values())
    assert client.get(f"/api/comparison/history?symbol={symbol}").json()["points"]
    export = client.get(f"/api/export?symbol={symbol}")
    assert f"crosstick-{symbol}-history.csv" in export.headers["content-disposition"]


def test_thresholds_and_scenarios_do_not_change_other_assets(client):
    client.put("/api/settings?symbol=ETH", json={"threshold": .2})
    assert client.get("/api/settings?symbol=ETH").json()["threshold"] == .2
    assert client.get("/api/settings").json()["threshold"] == 100
    client.post("/api/demo/scenario?symbol=SOL", json={"action": "pause"})
    assert client.get("/api/prices/latest?symbol=SOL").json()["demo"]["paused_sources"] == ["coinbase"]
    assert client.get("/api/prices/latest?symbol=BTC").json()["demo"]["paused_sources"] == []


def test_asset_catalog_invalid_symbol_and_deep_links(client):
    assert [a["symbol"] for a in client.get("/api/assets").json()["assets"]] == ["BTC", "ETH", "SOL"]
    assert client.get("/api/prices/latest?symbol=DOGE").status_code == 422
    for path in ("/history?symbol=SOL", "/alerts?symbol=ETH", "/pipeline"):
        assert client.get(path).status_code == 200


def test_inactive_asset_heartbeat_is_not_starved_by_other_coins(client):
    with client.websocket_connect("/ws/prices?symbol=SOL") as socket:
        for _ in range(30):
            if socket.receive_json()["comparison"]["status"] == "fresh":
                break
        else:
            raise AssertionError("SOL did not start fresh")
        for source in ("binance", "coinbase"):
            client.post("/api/demo/scenario?symbol=SOL", json={"action": "pause", "source": source})
        for _ in range(30):
            payload = socket.receive_json()
            assert payload["symbol"] == "SOL"
            if payload["comparison"]["status"] == "stale":
                break
        else:
            raise AssertionError("Other symbols starved the heartbeat")
