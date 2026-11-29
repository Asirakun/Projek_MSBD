import csv
import io

import pytest


def receive_until(socket, predicate, limit=100):
    for _ in range(limit):
        payload = socket.receive_json()
        if predicate(payload):
            return payload
    raise AssertionError("Expected stream state was never received")


def test_dashboard_and_websocket_stream(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "CrossTick" in response.text
    with client.websocket_connect("/ws/prices") as socket:
        payload = receive_until(socket, lambda p: p["comparison"]["status"] == "fresh")
    assert payload["simulated"] is True
    assert payload["prices"]["binance"]["price"] > 0
    assert payload["prices"]["coinbase"]["price"] > 0
    assert payload["comparison"]["diff"] == pytest.approx(
        payload["prices"]["binance"]["price"] - payload["prices"]["coinbase"]["price"]
    )


def test_rapid_websocket_disconnects_release_subscriptions(client):
    for symbol in ("BTC", "ETH", "SOL") * 5:
        with client.websocket_connect(f"/ws/prices?symbol={symbol}") as socket:
            assert socket.receive_json()["symbol"] == symbol
    assert not client.app.state.market.state.subscribers


def test_source_pause_staleness_and_recovery_without_new_ticks(client):
    with client.websocket_connect("/ws/prices") as socket:
        receive_until(socket, lambda p: p["comparison"]["status"] == "fresh")
        for source in ("binance", "coinbase"):
            assert client.post("/api/demo/scenario", json={"action": "pause", "source": source}).status_code == 200
        stale = receive_until(socket, lambda p: p["comparison"]["status"] == "stale", limit=30)
        assert stale["comparison"]["diff"] is None
        assert not stale["comparison"]["threshold_exceeded"]
        for source in ("binance", "coinbase"):
            client.post("/api/demo/scenario", json={"action": "resume", "source": source})
        fresh = receive_until(socket, lambda p: p["comparison"]["status"] == "fresh")
        assert fresh["comparison"]["diff_pct"] is not None


def test_alert_stream_settings_and_durable_audit(client):
    assert client.put("/api/settings", json={"threshold": 0.5}).json()["threshold"] == 0.5
    with client.websocket_connect("/ws/alerts") as socket:
        assert socket.receive_json()["type"] == "alerts"
        client.post("/api/demo/scenario", json={"action": "spike"})
        alert = receive_until(socket, lambda p: p["type"] == "alert", limit=15)
    assert abs(alert["diff_pct"]) > alert["threshold"]
    records = client.get("/api/alerts").json()["alerts"]
    assert any(item["id"] == alert["id"] for item in records)


@pytest.mark.parametrize("threshold", [0, -1, 100.1, "NaN", "Infinity", None])
def test_invalid_thresholds_are_rejected(client, threshold):
    assert client.put("/api/settings", json={"threshold": threshold}).status_code == 422


@pytest.mark.parametrize("path", ["/api/comparison/history?minutes=0", "/api/prices/history?bucket_seconds=0", "/api/market/overview?minutes=1441", "/api/export?minutes=1441", "/api/export?bucket_seconds=0", "/api/export?bucket_seconds=301", "/api/alerts?limit=101"])
def test_query_limits(client, path):
    assert client.get(path).status_code == 422


def test_history_export_and_observability(client):
    with client.websocket_connect("/ws/prices") as socket:
        receive_until(socket, lambda p: p["comparison"]["status"] == "fresh")
    history = client.get("/api/comparison/history").json()
    assert history["points"]
    assert history["simulated"] is True
    response = client.get("/api/export")
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert rows and rows[0]["simulated"] == "True"
    assert "attachment" in response.headers["content-disposition"]
    assert "crypto_ticks_total" in client.get("/metrics").text
    health = client.get("/health").json()
    assert health["services"] == {"latest_state": "up", "history": "up"}
    assert client.get("/api/prices/latest").headers["cache-control"] == "no-store"


def test_market_overview_returns_all_enabled_assets(client):
    response = client.get("/api/market/overview?minutes=180")
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    overview = response.json()
    assert overview["minutes"] == 180 and overview["source"] == "binance" and overview["simulated"] is True
    assert [asset["symbol"] for asset in overview["assets"]] == ["BTC", "ETH", "SOL"]


def test_foreign_origin_cannot_change_settings(client):
    assert client.put("/api/settings", json={"threshold": 1}, headers={"Origin": "https://unrelated.example"}).status_code == 403
    assert client.get("/api/settings").json()["threshold"] == 100


def test_non_standard_json_nan_is_rejected_without_server_error(client):
    response = client.put("/api/settings", content='{"threshold":NaN}', headers={"Content-Type": "application/json"})
    assert response.status_code == 422
