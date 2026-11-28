from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from crypto.config import Settings
from crypto.demo import synthetic_raw
from crypto.domain import compare_prices, epoch_ms, normalize_event
from crypto.feeds import trade_event
from crypto.readiness import Readiness


def test_normal_configuration_requires_real_infrastructure():
    settings = Settings(_env_file=None)
    assert settings.app_mode == "live" and not settings.simulated


@pytest.mark.parametrize("field,value", [
    ("coinbase_ws_url", "ws://example.org"),
    ("binance_ws_url", "wss://user:secret@example.org"),
    ("exchange_dns_over_https", "http://resolver.example/dns-query"),
    ("exchange_dns_over_https", "https://resolver.example/dns-query?token=secret"),
])
def test_insecure_feed_settings_are_rejected(field, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})


def test_protocol_ignores_snapshots_and_surfaces_subscription_rejection():
    assert trade_event('{"type":"last_match"}', "coinbase") is None
    assert trade_event('{"type":"heartbeat"}', "coinbase") is None
    with pytest.raises(ConnectionError):
        trade_event('{"code":2,"msg":"Invalid request"}', "binance")
    with pytest.raises(ConnectionError):
        trade_event('{"type":"error","message":"invalid product"}', "coinbase")


def service():
    now = epoch_ms()
    pairs = {symbol: {source: normalize_event(source, synthetic_raw(source, now, symbol=symbol))
                     for source in ("binance", "coinbase")} for symbol in ("BTC", "ETH", "SOL")}
    return SimpleNamespace(settings=Settings(_env_file=None),
                           state=SimpleNamespace(health=AsyncMock(return_value=True),
                                                 get_latest=AsyncMock(side_effect=lambda symbol: pairs[symbol])),
                           history=SimpleNamespace(health=AsyncMock(return_value=True),
                                                   ingestion_ready=AsyncMock(return_value=True)))


async def test_demo_and_simulated_pipeline_cannot_pass_release_gate():
    for mode, source in (("demo", "exchange"), ("live", "simulated")):
        market = service()
        market.settings = Settings(_env_file=None, app_mode=mode, data_source=source)
        result = await Readiness(market).check()
        assert result["status"] == "not_ready" and result["simulated"]
        market.state.health.assert_not_awaited()


async def test_missing_kafka_fails_even_when_cached_prices_and_sql_are_available(monkeypatch):
    monkeypatch.setattr("crypto.readiness.broker_ready", AsyncMock(return_value=False))
    result = await Readiness(service()).check()
    assert result["status"] == "not_ready"
    assert result["services"]["kafka"] == "down"


async def test_every_asset_requires_history_and_both_sources(monkeypatch):
    monkeypatch.setattr("crypto.readiness.broker_ready", AsyncMock(return_value=True))
    market = service()
    market.history.ingestion_ready = AsyncMock(side_effect=lambda symbol: symbol != "SOL")
    result = await Readiness(market).check()
    assert result["status"] == "not_ready"
    assert result["assets"]["BTC"]["ready"]
    assert not result["assets"]["SOL"]["ready"]
    market = service()
    market.state.get_latest = AsyncMock(return_value={})
    assert (await Readiness(market).check())["status"] == "not_ready"


async def test_live_gate_reports_ready_only_when_full_stack_checks_pass(monkeypatch):
    broker = AsyncMock(return_value=True)
    monkeypatch.setattr("crypto.readiness.broker_ready", broker)
    readiness = Readiness(service())
    assert (await readiness.check())["status"] == "ready"
    assert (await readiness.check())["status"] == "ready"
    assert broker.await_count == 1


def test_api_distinguishes_liveness_from_real_data_readiness(client):
    assert client.get("/health/live").status_code == 200
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["reason"] == "real_exchange_data_required"


async def test_quiet_market_readiness_does_not_relax_comparison_freshness(monkeypatch):
    monkeypatch.setattr("crypto.readiness.broker_ready", AsyncMock(return_value=True))
    market = service()
    market.settings = Settings(_env_file=None, enabled_symbols=("BTC",))
    stamp = epoch_ms() - 2000
    pair = {source: normalize_event(source, synthetic_raw(source, stamp)) for source in ("binance", "coinbase")}
    market.state.get_latest = AsyncMock(return_value=pair)
    assert (await Readiness(market).check())["status"] == "ready"
    comparison = compare_prices(pair, threshold=.5)
    assert comparison.status == "stale" and comparison.diff is None


@pytest.mark.parametrize("age", [31_000, -2000])
async def test_frozen_or_future_dated_stream_cannot_pass_readiness(monkeypatch, age):
    monkeypatch.setattr("crypto.readiness.broker_ready", AsyncMock(return_value=True))
    market = service()
    market.settings = Settings(_env_file=None, enabled_symbols=("BTC",))
    stamp = epoch_ms() - age
    pair = {source: normalize_event(source, synthetic_raw(source, stamp)) for source in ("binance", "coinbase")}
    market.state.get_latest = AsyncMock(return_value=pair)
    assert (await Readiness(market).check())["status"] == "not_ready"
