import pytest

from crypto.demo import synthetic_raw
from crypto.domain import Tick, compare_prices, iso_time, make_alert, normalize_event

NOW = 1_795_845_600_000


def tick(source, price=100_000, timestamp=NOW):
    return Tick(source=source, price=price, normalized_price_usd=price,
                quantity=0.01, source_timestamp=timestamp, ingested_at=iso_time(timestamp))


@pytest.mark.parametrize("source", ["binance", "coinbase"])
def test_exchange_normalization(source):
    raw = synthetic_raw(source, NOW)
    result = normalize_event(source, raw, now_ms=NOW)
    assert result.symbol == "BTC"
    assert result.source_timestamp == NOW
    assert result.normalized_price_usd == result.price
    assert result.price > 0 and result.quantity > 0
    assert result.ingested_at == iso_time(NOW)


@pytest.mark.parametrize("source,field", [("binance", "p"), ("coinbase", "price")])
@pytest.mark.parametrize("value", ["0", "-10", "NaN", "Infinity", None, True, "bad"])
def test_rejects_invalid_prices(source, field, value):
    raw = synthetic_raw(source, NOW)
    raw[field] = value
    with pytest.raises(ValueError):
        normalize_event(source, raw, now_ms=NOW)


@pytest.mark.parametrize("source,field", [("binance", "q"), ("coinbase", "size")])
def test_rejects_zero_quantity(source, field):
    raw = synthetic_raw(source, NOW)
    raw[field] = "0"
    with pytest.raises(ValueError, match="quantity"):
        normalize_event(source, raw, now_ms=NOW)


@pytest.mark.parametrize("offset", [-60_001, 60_001])
@pytest.mark.parametrize("source", ["binance", "coinbase"])
def test_rejects_unreasonable_source_clock(source, offset):
    with pytest.raises(ValueError, match="60 seconds"):
        normalize_event(source, synthetic_raw(source, NOW + offset), now_ms=NOW)


def test_coinbase_requires_timezone_and_match_not_last_match():
    raw = synthetic_raw("coinbase", NOW)
    raw["time"] = "2026-11-28T10:00:00"
    with pytest.raises(ValueError, match="timestamp"):
        normalize_event("coinbase", raw, now_ms=NOW)
    raw = synthetic_raw("coinbase", NOW)
    raw["type"] = "last_match"
    with pytest.raises(ValueError, match="match"):
        normalize_event("coinbase", raw, now_ms=NOW)


def test_rejects_wrong_pair():
    raw = synthetic_raw("binance", NOW)
    raw["s"] = "DOGEUSDT"
    with pytest.raises(ValueError, match="Unsupported"):
        normalize_event("binance", raw, now_ms=NOW)


def test_precise_difference_and_percentage():
    result = compare_prices({"binance": tick("binance", 100_000.50), "coinbase": tick("coinbase")}, now_ms=NOW)
    assert result.diff == 0.5
    assert result.diff_pct == 0.0005  # $0.50 / $100,000 * 100, not 0.05%.
    assert not result.threshold_exceeded


@pytest.mark.parametrize("price", [100_600, 99_400])
def test_alert_uses_absolute_discrepancy_in_both_directions(price):
    result = compare_prices({"binance": tick("binance", price), "coinbase": tick("coinbase")}, now_ms=NOW)
    assert result.threshold_exceeded
    assert abs(result.diff_pct) == pytest.approx(0.6)
    assert make_alert(result, 0.5).diff_pct == result.diff_pct


def test_threshold_is_strictly_greater():
    result = compare_prices({"binance": tick("binance", 100_500), "coinbase": tick("coinbase")}, now_ms=NOW)
    assert result.diff_pct == 0.5
    assert not result.threshold_exceeded


@pytest.mark.parametrize("a_ts,b_ts", [(NOW, NOW - 1000), (NOW - 2000, NOW - 2000), (NOW + 2000, NOW)])
def test_stale_or_future_pairs_have_no_difference_or_alert(a_ts, b_ts):
    result = compare_prices({"binance": tick("binance", 110_000, a_ts), "coinbase": tick("coinbase", 100_000, b_ts)}, now_ms=NOW)
    assert result.status == "stale"
    assert result.diff is None and result.diff_pct is None
    assert not result.threshold_exceeded
    with pytest.raises(ValueError):
        make_alert(result, 0.5)


def test_missing_source_waits():
    result = compare_prices({"binance": tick("binance")}, now_ms=NOW)
    assert result.status == "waiting"
    assert result.diff is None


def test_price_with_999ms_gap_remains_comparable():
    assert compare_prices({"binance": tick("binance"), "coinbase": tick("coinbase", timestamp=NOW - 999)}, now_ms=NOW).status == "fresh"
