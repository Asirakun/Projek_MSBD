"""Pure normalization and comparison rules shared by demo and Kafka workers."""

import math
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from crypto.assets import Symbol, resolve_product

Source = Literal["binance", "coinbase"]
SOURCES = ("binance", "coinbase")


def epoch_ms() -> int:
    return time.time_ns() // 1_000_000


def iso_time(timestamp_ms: int | None = None) -> str:
    value = timestamp_ms if timestamp_ms is not None else epoch_ms()
    return datetime.fromtimestamp(value / 1000, UTC).isoformat()


class Tick(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)
    symbol: Symbol = "BTC"
    source: Source
    price: float = Field(gt=0)
    quantity: float = Field(gt=0)
    source_timestamp: int = Field(gt=0)
    ingested_at: str
    normalized_price_usd: float = Field(gt=0)
    trade_id: str = ""


class Comparison(BaseModel):
    symbol: Symbol = "BTC"
    time: str
    timestamp: int
    price_binance: float | None = None
    price_coinbase: float | None = None
    diff: float | None = None
    diff_pct: float | None = None
    status: Literal["fresh", "stale", "waiting"]
    threshold_exceeded: bool = False
    timestamp_gap_ms: int | None = None
    reason: str | None = None
    event_id: str = ""


class Alert(BaseModel):
    id: str
    symbol: Symbol = "BTC"
    time: str
    timestamp: int
    diff_pct: float
    threshold: float
    price_binance: float
    price_coinbase: float
    message: str


def _positive(value: object, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{field} must be finite and greater than zero")
    return number


def normalize_event(
    source: Source,
    raw: dict,
    *,
    now_ms: int | None = None,
    ingested_at: str | None = None,
) -> Tick:
    now_ms = now_ms if now_ms is not None else epoch_ms()
    if source == "binance":
        symbol = resolve_product(source, raw.get("s"))
        if raw.get("e", "trade") != "trade":
            raise ValueError("Expected Binance trade")
        price = _positive(raw.get("p"), "price")
        quantity = _positive(raw.get("q"), "quantity")
        raw_timestamp = raw.get("T")
        if isinstance(raw_timestamp, bool) or not isinstance(raw_timestamp, int):
            raise ValueError("Binance timestamp must be an integer in milliseconds")
        timestamp = raw_timestamp
        trade_id = str(raw.get("t", ""))
    elif source == "coinbase":
        symbol = resolve_product(source, raw.get("product_id"))
        if raw.get("type") != "match":
            raise ValueError("Expected Coinbase match")
        price = _positive(raw.get("price"), "price")
        quantity = _positive(raw.get("size"), "quantity")
        try:
            parsed = datetime.fromisoformat(str(raw["time"]).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("Coinbase time must include a timezone")
            timestamp = int(parsed.timestamp() * 1000)
        except (KeyError, ValueError, TypeError, OverflowError) as exc:
            raise ValueError("Invalid Coinbase timestamp") from exc
        trade_id = str(raw.get("trade_id", ""))
    else:
        raise ValueError(f"Unsupported source: {source}")
    if abs(timestamp - now_ms) > 60_000:
        raise ValueError("Source timestamp is more than 60 seconds from current time")
    return Tick(
        symbol=symbol,
        source=source,
        price=price,
        quantity=quantity,
        source_timestamp=timestamp,
        ingested_at=ingested_at or iso_time(now_ms),
        normalized_price_usd=price,  # Explicit project assumption: 1 USDT = 1 USD.
        trade_id=trade_id,
    )


def compare_prices(
    latest: dict[str, Tick],
    *,
    threshold: float = 0.5,
    stale_ms: int = 1000,
    now_ms: int | None = None,
    event_id: str = "",
    symbol: Symbol = "BTC",
) -> Comparison:
    now_ms = now_ms if now_ms is not None else epoch_ms()
    a, b = latest.get("binance"), latest.get("coinbase")
    identities = {tick.symbol for tick in latest.values()}
    if len(identities) > 1:
        raise ValueError("Cannot compare different assets")
    if identities:
        symbol = next(iter(identities))
    fields = {
        "symbol": symbol,
        "time": iso_time(now_ms),
        "timestamp": now_ms,
        "price_binance": a.normalized_price_usd if a else None,
        "price_coinbase": b.normalized_price_usd if b else None,
        "event_id": event_id,
    }
    if not a or not b:
        return Comparison(**fields, status="waiting", reason="Menunggu kedua sumber harga")
    gap = abs(a.source_timestamp - b.source_timestamp)
    if (
        gap >= stale_ms
        or now_ms - min(a.source_timestamp, b.source_timestamp) >= stale_ms
        or max(a.source_timestamp, b.source_timestamp) > now_ms + stale_ms
    ):
        return Comparison(
            **fields,
            status="stale",
            timestamp_gap_ms=gap,
            reason="Harga kedua bursa tidak berada dalam jendela kesegaran",
        )
    diff = Decimal(str(a.normalized_price_usd)) - Decimal(str(b.normalized_price_usd))
    diff_pct = diff / Decimal(str(b.normalized_price_usd)) * 100
    return Comparison(
        **fields,
        status="fresh",
        diff=float(diff),
        diff_pct=float(diff_pct),
        timestamp_gap_ms=gap,
        threshold_exceeded=abs(diff_pct) > Decimal(str(threshold)),
    )


def make_alert(comparison: Comparison, threshold: float) -> Alert:
    if comparison.status != "fresh" or not comparison.threshold_exceeded:
        raise ValueError("Only fresh comparisons exceeding the threshold may trigger alerts")
    return Alert(
        id=comparison.event_id or f"{comparison.symbol}:{comparison.timestamp}",
        symbol=comparison.symbol,
        time=comparison.time,
        timestamp=comparison.timestamp,
        diff_pct=comparison.diff_pct,
        threshold=threshold,
        price_binance=comparison.price_binance,
        price_coinbase=comparison.price_coinbase,
        message=f"Selisih {comparison.symbol} {comparison.diff_pct:+.3f}% melewati ambang {threshold:g}%",
    )
