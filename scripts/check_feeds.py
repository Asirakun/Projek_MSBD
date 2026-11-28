"""Verify actual trades for every enabled asset, with verified exchange certificates."""

import argparse
import asyncio
import json
import ssl

from crypto.config import get_settings
from crypto.domain import epoch_ms, normalize_event
from crypto.feeds import connect_feed, subscribe_feed, trade_event


async def check(source: str, settings=None, timeout: float = 30) -> dict:
    settings = settings or get_settings()
    latencies = {}
    result = {"source": source, "connected": False, "normalized": False,
              "latency_ms_by_asset": latencies, "missing_assets": list(settings.enabled_symbols)}
    try:
        async with asyncio.timeout(timeout):
            async with connect_feed(source, settings) as socket:
                result["connected"] = True
                await subscribe_feed(socket, source, settings.enabled_symbols)
                while True:
                    raw = trade_event(await socket.recv(), source)
                    if raw is None:
                        continue
                    tick = normalize_event(source, raw)
                    if tick.symbol not in settings.enabled_symbols:
                        continue
                    latencies[tick.symbol] = epoch_ms() - tick.source_timestamp
                    result["missing_assets"] = [s for s in settings.enabled_symbols if s not in latencies]
                    if not result["missing_assets"]:
                        result["normalized"] = True
                        return result
    except ssl.SSLCertVerificationError:
        result.update(error="tls_certificate", detail="Sertifikat bursa tidak dipercaya. Periksa waktu sistem, DNS, antivirus/proxy, atau EXCHANGE_CA_FILE dari administrator jaringan.")
    except TimeoutError:
        result.update(error="timeout", detail="Koneksi atau trade belum diterima sebelum batas waktu. Periksa jaringan dan aset yang belum diterima.")
    except Exception as exc:
        result.update(error=type(exc).__name__, detail=str(exc))
    return result


async def inspect_feeds(timeout=30):
    results = await asyncio.gather(check("binance", timeout=timeout), check("coinbase", timeout=timeout))
    settings = get_settings()
    clock_healthy = all(-settings.stale_threshold_ms <= age for r in results for age in r["latency_ms_by_asset"].values())
    return {"simulated": False, "passed": clock_healthy and all(r["normalized"] for r in results),
            "clock_healthy": clock_healthy, "feeds": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=30, choices=range(5, 121), metavar="5..120")
    args = parser.parse_args()
    result = asyncio.run(inspect_feeds(args.timeout))
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
