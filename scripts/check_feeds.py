"""Check public exchange connectivity without placing orders or using credentials."""

import asyncio
import json

import websockets

from crypto.config import get_settings
from crypto.domain import epoch_ms, normalize_event


async def check(source: str) -> dict:
    settings = get_settings()
    url = settings.binance_ws_url if source == "binance" else settings.coinbase_ws_url
    try:
        async with asyncio.timeout(20):
            async with websockets.connect(url, open_timeout=8, close_timeout=2) as socket:
                if source == "coinbase":
                    await socket.send(json.dumps({"type": "subscribe", "product_ids": ["BTC-USD"], "channels": ["matches", "heartbeat"]}))
                async for message in socket:
                    event = json.loads(message)
                    if (source == "binance" and event.get("e") == "trade") or (source == "coinbase" and event.get("type") == "match"):
                        tick = normalize_event(source, event)
                        return {"source": source, "connected": True, "normalized": True,
                                "latency_ms": max(0, epoch_ms() - tick.source_timestamp)}
        return {"source": source, "connected": False, "error": "No trade received"}
    except Exception as exc:
        return {"source": source, "connected": False, "error": str(exc) or type(exc).__name__}


async def main():
    results = await asyncio.gather(check("binance"), check("coinbase"))
    print(json.dumps(results, indent=2))
    return 0 if all(result["connected"] for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
