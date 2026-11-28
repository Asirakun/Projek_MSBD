"""Shared exchange protocol and verified TLS for the producer and diagnostic tool."""

import json
import ssl
from contextlib import asynccontextmanager
from ipaddress import ip_address
from urllib.parse import urlsplit

import httpx
import websockets

from crypto.assets import ASSETS


async def resolve_feed(hostname, resolver, context):
    async with httpx.AsyncClient(timeout=5, verify=context) as client:
        response = await client.get(resolver, params={"name": hostname, "type": "A"},
                                    headers={"Accept": "application/dns-json"})
        response.raise_for_status()
        payload = response.json()
    addresses = [r["data"] for r in payload.get("Answer", []) if r.get("type") == 1]
    if payload.get("Status") != 0 or not addresses:
        raise ConnectionError("DNS-over-HTTPS returned no exchange IPv4 address")
    for address in addresses:
        if not ip_address(address).is_global:
            raise ConnectionError("Exchange DNS must resolve to public addresses")
    return list(dict.fromkeys(addresses))[:4]


@asynccontextmanager
async def connect_feed(source, settings):
    url = settings.binance_ws_url if source == "binance" else settings.coinbase_ws_url
    context = ssl.create_default_context()
    if settings.exchange_ca_file:
        # Add an operator-provided CA, preserving hostname and certificate verification.
        context.load_verify_locations(cafile=settings.exchange_ca_file)
    options = dict(ssl=context, open_timeout=8, ping_interval=20, ping_timeout=20,
                   close_timeout=2, max_queue=256)
    if settings.exchange_dns_over_https:
        hostname = urlsplit(url).hostname
        addresses = await resolve_feed(hostname, settings.exchange_dns_over_https, context)
        # Only connection routing changes. URL, HTTP Host and TLS hostname stay original.
        options.update(proxy=None, server_hostname=hostname)
    else:
        addresses = [None]
    for address in addresses:
        try:
            socket = await websockets.connect(url, **options, **({"host": address} if address else {}))
            break
        except (OSError, TimeoutError):
            if address == addresses[-1]:
                raise
    try:
        yield socket
    finally:
        await socket.close()


async def subscribe_feed(socket, source, symbols):
    payload = {
        "method": "SUBSCRIBE",
        "params": [ASSETS[symbol].binance_symbol.lower() + "@trade" for symbol in symbols],
        "id": 2,
    } if source == "binance" else {
        "type": "subscribe", "product_ids": [ASSETS[symbol].coinbase_product for symbol in symbols],
        "channels": ["matches", "heartbeat"],
    }
    await socket.send(json.dumps(payload))


def trade_event(message, source):
    raw = json.loads(message)
    if not isinstance(raw, dict):
        raise ValueError("Feed message must be an object")
    raw = raw.get("data", raw)
    if not isinstance(raw, dict):
        raise ValueError("Feed data must be an object")
    if raw.get("type") == "error" or raw.get("e") == "serverShutdown" or "code" in raw:
        raise ConnectionError(f"{source} rejected subscription or closed the stream")
    expected = raw.get("e") == "trade" if source == "binance" else raw.get("type") == "match"
    return raw if expected else None
