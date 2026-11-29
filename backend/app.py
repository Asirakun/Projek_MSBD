import asyncio
import csv
import io
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from asyncpg import PostgresConnectionError
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field
from redis.exceptions import RedisError
from pymongo.errors import PyMongoError

from backend.auth import login_router
from backend.extensions import router as extensions_router
from crypto.news import NewsStore
from crypto.trading import TradingStore

from crypto.config import Settings, get_settings
from crypto.assets import Symbol, asset_payloads
from crypto.demo import DemoEngine
from crypto.domain import SOURCES, epoch_ms
from crypto.history import PostgresHistory, SqliteHistory
from crypto.observability import configure_logging
from crypto.readiness import Readiness
from crypto.service import MarketService
from crypto.state import MemoryState, RedisState

STATIC = Path(__file__).resolve().parent.parent / "dashboard" / "static"
log = logging.getLogger("api")


class ThresholdUpdate(BaseModel):
    threshold: float = Field(gt=0, le=100, allow_inf_nan=False, strict=True)


class DemoScenario(BaseModel):
    action: Literal["spike", "pause", "resume"]
    source: Literal["binance", "coinbase"] = "coinbase"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging(settings.log_level)
        state = MemoryState(settings.discrepancy_threshold) if settings.app_mode == "demo" else RedisState(
            settings.redis_url, settings.discrepancy_threshold
        )
        history = SqliteHistory(settings.demo_db_path, settings.retention_days) if settings.app_mode == "demo" else PostgresHistory(
            settings.timescale_dsn, settings.retention_days
        )
        tasks = []
        app.state.news = None
        app.state.trading = None
        extensions = []
        try:
            await state.start()
            await history.start()
            service = MarketService(settings, state, history)
            app.state.market = service
            app.state.readiness = Readiness(service)
            trading = TradingStore(settings)
            extensions.append(trading)
            try:
                await trading.start()
                app.state.trading = trading
            except Exception as exc:
                log.warning('Trading storage unavailable (%s)', type(exc).__name__)
            if settings.app_mode == 'live':
                news = NewsStore(settings)
                extensions.append(news)
                try:
                    await news.start()
                    app.state.news = news
                except Exception as exc:
                    log.warning('News storage unavailable (%s)', type(exc).__name__)
                    # Keep the client so reads can recover after MongoDB returns.
                    app.state.news = news
            if settings.app_mode == "demo":
                service.demo = DemoEngine(service)
                await service.demo.seed_history()
                # Restore recent alert audit entries after a local restart.
                for symbol in settings.enabled_symbols:
                    for row in reversed(await history.alerts(10, symbol)):
                        from crypto.domain import Alert
                        await state.save_alert(Alert.model_validate(row))
                tasks.append(asyncio.create_task(service.demo.run(), name="demo-prices"))
            log.info("Dashboard started: mode=%s simulated=%s", settings.app_mode, settings.simulated)
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await asyncio.gather(history.close(), state.close(), *(store.close() for store in extensions), return_exceptions=True)

    app = FastAPI(title="CrossTick API", version="2.0.0", lifespan=lifespan)
    app.include_router(extensions_router)
    app.include_router(login_router(
        STATIC,
        settings.crosstick_login_username,
        settings.crosstick_login_password_hash.get_secret_value(),
        settings.crosstick_login_session_secret.get_secret_value(),
    ))

    def require_symbol(symbol: Symbol = "BTC") -> Symbol:
        if symbol not in settings.enabled_symbols:
            raise HTTPException(404, "Koin ini belum diaktifkan")
        return symbol

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # Do not echo non-finite numeric input into a JSON error response.
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]})

    @app.middleware("http")
    async def headers_and_origin_guard(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin and urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Cross-origin writes are not allowed"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/api/") or request.url.path == "/health":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ConnectionError)
    async def connection_error(request: Request, exc: ConnectionError):
        return JSONResponse({"detail": "Layanan data sementara tidak tersedia"}, status_code=503)

    for failure in (RedisError, PostgresConnectionError, PyMongoError, TimeoutError):
        app.add_exception_handler(failure, connection_error)

    @app.get("/", include_in_schema=False)
    @app.get("/history", include_in_schema=False)
    @app.get("/alerts", include_in_schema=False)
    @app.get("/pipeline", include_in_schema=False)
    @app.get("/news", include_in_schema=False)
    @app.get("/simulation", include_in_schema=False)
    async def dashboard():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/prices/latest")
    async def latest(symbol: Symbol = Depends(require_symbol)):
        return await app.state.market.snapshot(symbol)

    @app.get("/api/assets")
    async def assets():
        return {
            "assets": [a for a in asset_payloads() if a["symbol"] in settings.enabled_symbols],
            "default_symbol": "BTC" if "BTC" in settings.enabled_symbols else settings.enabled_symbols[0],
            "web_login": bool(settings.crosstick_login_username),
        }

    @app.get("/api/market/overview")
    async def market_overview(minutes: int = Query(60, ge=1, le=1440)):
        return await app.state.market.market_overview(minutes)

    @app.get("/api/comparison/history")
    async def comparison_history(
        minutes: int = Query(60, ge=1, le=1440),
        bucket_seconds: int = Query(5, ge=1, le=300),
        symbol: Symbol = Depends(require_symbol),
    ):
        return {"symbol": symbol, "minutes": minutes, "bucket_seconds": bucket_seconds,
                "simulated": settings.simulated,
                "points": await app.state.market.history.comparisons(minutes, bucket_seconds, symbol)}

    @app.get("/api/prices/history")
    async def price_history(
        minutes: int = Query(60, ge=1, le=1440),
        bucket_seconds: int = Query(5, ge=1, le=300),
        symbol: Symbol = Depends(require_symbol),
    ):
        return {"symbol": symbol, "simulated": settings.simulated,
                "points": await app.state.market.history.ticks(minutes, bucket_seconds, symbol)}

    @app.get("/api/alerts")
    async def alerts(limit: int = Query(10, ge=1, le=100), symbol: Symbol = Depends(require_symbol)):
        # SQL is the audit source; fall back to the latest-state store on a history outage.
        try:
            items = await app.state.market.history.alerts(limit, symbol)
        except Exception:
            log.warning("Alert audit unavailable; returning recent cache")
            items = await app.state.market.state.get_alerts(min(limit, 10), symbol)
        return {"symbol": symbol, "alerts": items}

    @app.get("/api/settings")
    async def read_settings(symbol: Symbol = Depends(require_symbol)):
        return {"symbol": symbol, "threshold": await app.state.market.state.get_threshold(symbol),
                "stale_threshold_ms": settings.stale_threshold_ms,
                "cooldown_seconds": settings.alert_cooldown_seconds}

    @app.put("/api/settings")
    async def update_settings(payload: ThresholdUpdate, symbol: Symbol = Depends(require_symbol)):
        service = app.state.market
        await service.state.set_threshold(payload.threshold, symbol)
        await service.state.publish("channel:prices", await service.snapshot(symbol))
        return await read_settings(symbol)

    @app.post("/api/demo/scenario")
    async def scenario(payload: DemoScenario, symbol: Symbol = Depends(require_symbol)):
        service = app.state.market
        if settings.app_mode != "demo" or service.demo is None:
            raise HTTPException(409, "Kontrol simulasi hanya tersedia dalam mode demo lokal")
        service.demo.scenario(payload.action, payload.source, symbol)
        return {"ok": True, "symbol": symbol, **service.demo.status(symbol)}

    @app.get("/api/export")
    async def export(minutes: int = Query(60, ge=1, le=1440), symbol: Symbol = Depends(require_symbol), bucket_seconds: int = Query(5, ge=1, le=300)):
        points = await app.state.market.history.comparisons(minutes, bucket_seconds, symbol)
        out = io.StringIO(newline="")
        fields = ["timestamp", "price_binance", "price_coinbase", "diff", "diff_pct", "max_abs_diff_pct", "samples", "simulated", "symbol"]
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        for point in points:
            writer.writerow({**point, "simulated": settings.simulated, "symbol": symbol})
        return Response(
            out.getvalue(), media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="crosstick-{symbol}-history.csv"'},
        )

    @app.get("/health")
    async def health(symbol: Symbol = Depends(require_symbol)):
        service = app.state.market
        cache_ok, db_ok = await asyncio.gather(service.state.health(), service.history.health())
        source_health = {}
        try:
            prices = await service.state.get_latest(symbol)
            for source in SOURCES:
                tick = prices.get(source)
                age = max(0, epoch_ms() - tick.source_timestamp) if tick else None
                source_health[source] = {"status": "up" if age is not None and age < 5000 else "stale", "age_ms": age}
        except Exception:
            source_health = {source: {"status": "unknown", "age_ms": None} for source in SOURCES}
        sources_ok = all(value["status"] == "up" for value in source_health.values())
        result = {"status": "ok" if cache_ok and db_ok and sources_ok else "degraded",
                "mode": settings.app_mode, "simulated": settings.simulated,
                "services": {"latest_state": "up" if cache_ok else "down",
                             "history": "up" if db_ok else "down"},
                "symbol": symbol, "enabled_symbols": settings.enabled_symbols,
                "sources": source_health, "server_timestamp": epoch_ms()}
        if settings.app_mode == "live":
            pipeline = await app.state.readiness.check()
            result["pipeline"] = pipeline
            result["services"]["kafka"] = pipeline["services"].get("kafka", "unknown")
            if pipeline["status"] != "ready":
                result["status"] = "degraded"
        return result

    @app.get("/health/live")
    async def liveness():
        return {"status": "alive", "mode": settings.app_mode}

    @app.get("/health/ready")
    async def readiness():
        result = await app.state.readiness.check()
        return JSONResponse(result, status_code=200 if result["status"] == "ready" else 503)

    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    async def socket_stream(websocket: WebSocket, alerts_only: bool = False, symbol: str = "BTC"):
        origin = websocket.headers.get("origin")
        if origin and urlsplit(origin).netloc != websocket.headers.get("host"):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        service = app.state.market
        try:
            # Subscribe before the snapshot so there is no snapshot-to-subscribe event gap.
            async with service.state.subscribe() as queue:
                if alerts_only:
                    await websocket.send_json({"type": "alerts", "symbol": symbol, "alerts": await service.state.get_alerts(symbol=symbol)})
                else:
                    await websocket.send_json(await service.snapshot(symbol))

                async def sender():
                    deadline = asyncio.get_running_loop().time() + 1
                    while True:
                        try:
                            remaining = deadline - asyncio.get_running_loop().time()
                            if remaining <= 0:
                                raise TimeoutError
                            event = await asyncio.wait_for(queue.get(), timeout=remaining)
                        except TimeoutError:
                            payload = {"type": "heartbeat", "symbol": symbol, "timestamp": epoch_ms()} if alerts_only else await service.snapshot(symbol)
                        else:
                            if event["data"].get("symbol", "BTC") != symbol:
                                continue
                            if alerts_only:
                                if event["channel"] != "channel:alerts":
                                    continue
                                payload = {"type": "alert", **event["data"]}
                            else:
                                if event["channel"] != "channel:prices":
                                    continue
                                payload = event["data"]
                        # Bound stalled clients; price queues intentionally coalesce old updates.
                        await asyncio.wait_for(websocket.send_json(payload), timeout=5)
                        deadline = asyncio.get_running_loop().time() + 1

                async def receiver():
                    while True:
                        await websocket.receive_text()

                send = asyncio.create_task(sender())
                receive = asyncio.create_task(receiver())
                try:
                    done, _ = await asyncio.wait({send, receive}, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                finally:
                    send.cancel()
                    receive.cancel()
                    await asyncio.gather(send, receive, return_exceptions=True)
        except (asyncio.CancelledError, WebSocketDisconnect, TimeoutError, RuntimeError):
            # ASGI shutdown or an immediately closing client may cancel the connection
            # while its sender/receiver are being collected. Cleanup above still runs.
            pass
        except Exception:
            log.exception("WebSocket stream interrupted")
            try:
                await websocket.close(code=1011)
            except RuntimeError:
                pass

    @app.websocket("/ws/prices")
    async def prices_socket(websocket: WebSocket, symbol: Symbol = Depends(require_symbol)):
        await socket_stream(websocket, symbol=symbol)

    @app.websocket("/ws/alerts")
    async def alerts_socket(websocket: WebSocket, symbol: Symbol = Depends(require_symbol)):
        await socket_stream(websocket, alerts_only=True, symbol=symbol)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


app = create_app()
