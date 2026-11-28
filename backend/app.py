import asyncio
import csv
import io
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from crypto.config import Settings, get_settings
from crypto.demo import DemoEngine
from crypto.domain import SOURCES, epoch_ms
from crypto.history import PostgresHistory, SqliteHistory
from crypto.observability import configure_logging
from crypto.service import MarketService
from crypto.state import MemoryState, RedisState

STATIC = Path(__file__).resolve().parent.parent / "dashboard" / "static"
log = logging.getLogger("api")


class ThresholdUpdate(BaseModel):
    threshold: float = Field(gt=0, le=100, allow_inf_nan=False)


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
        try:
            await state.start()
            await history.start()
            service = MarketService(settings, state, history)
            app.state.market = service
            if settings.app_mode == "demo":
                service.demo = DemoEngine(service)
                await service.demo.seed_history()
                # Restore recent alert audit entries after a local restart.
                for row in reversed(await history.alerts(10)):
                    from crypto.domain import Alert
                    await state.save_alert(Alert.model_validate(row))
                tasks.append(asyncio.create_task(service.demo.run(), name="demo-prices"))
            log.info("Dashboard started: mode=%s simulated=%s", settings.app_mode, settings.simulated)
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await history.close()
            await state.close()

    app = FastAPI(title="CrossTick API", version="1.0.0", lifespan=lifespan)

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

    @app.get("/", include_in_schema=False)
    async def dashboard():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/prices/latest")
    async def latest():
        return await app.state.market.snapshot()

    @app.get("/api/comparison/history")
    async def comparison_history(
        minutes: int = Query(60, ge=1, le=1440),
        bucket_seconds: int = Query(5, ge=1, le=300),
    ):
        return {"symbol": "BTC", "minutes": minutes, "bucket_seconds": bucket_seconds,
                "simulated": settings.simulated,
                "points": await app.state.market.history.comparisons(minutes, bucket_seconds)}

    @app.get("/api/prices/history")
    async def price_history(
        minutes: int = Query(60, ge=1, le=1440),
        bucket_seconds: int = Query(5, ge=1, le=300),
    ):
        return {"symbol": "BTC", "simulated": settings.simulated,
                "points": await app.state.market.history.ticks(minutes, bucket_seconds)}

    @app.get("/api/alerts")
    async def alerts(limit: int = Query(10, ge=1, le=100)):
        # SQL is the audit source; fall back to the latest-state store on a history outage.
        try:
            items = await app.state.market.history.alerts(limit)
        except Exception:
            log.warning("Alert audit unavailable; returning recent cache")
            items = await app.state.market.state.get_alerts(min(limit, 10))
        return {"alerts": items}

    @app.get("/api/settings")
    async def read_settings():
        return {"threshold": await app.state.market.state.get_threshold(),
                "stale_threshold_ms": settings.stale_threshold_ms,
                "cooldown_seconds": settings.alert_cooldown_seconds}

    @app.put("/api/settings")
    async def update_settings(payload: ThresholdUpdate):
        service = app.state.market
        await service.state.set_threshold(payload.threshold)
        await service.state.publish("channel:prices", await service.snapshot())
        return await read_settings()

    @app.post("/api/demo/scenario")
    async def scenario(payload: DemoScenario):
        service = app.state.market
        if settings.app_mode != "demo" or service.demo is None:
            raise HTTPException(409, "Kontrol simulasi hanya tersedia dalam mode demo lokal")
        service.demo.scenario(payload.action, payload.source)
        return {"ok": True, **service.demo.status()}

    @app.get("/api/export")
    async def export(minutes: int = Query(60, ge=1, le=1440)):
        points = await app.state.market.history.comparisons(minutes, 5)
        out = io.StringIO(newline="")
        fields = ["timestamp", "price_binance", "price_coinbase", "diff", "diff_pct", "max_abs_diff_pct", "samples", "simulated"]
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        for point in points:
            writer.writerow({**point, "simulated": settings.simulated})
        return Response(
            out.getvalue(), media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="crosstick-BTC-history.csv"'},
        )

    @app.get("/health")
    async def health():
        service = app.state.market
        cache_ok, db_ok = await asyncio.gather(service.state.health(), service.history.health())
        source_health = {}
        try:
            prices = await service.state.get_latest()
            for source in SOURCES:
                tick = prices.get(source)
                age = max(0, epoch_ms() - tick.source_timestamp) if tick else None
                source_health[source] = {"status": "up" if age is not None and age < 5000 else "stale", "age_ms": age}
        except Exception:
            source_health = {source: {"status": "unknown", "age_ms": None} for source in SOURCES}
        sources_ok = all(value["status"] == "up" for value in source_health.values())
        return {"status": "ok" if cache_ok and db_ok and sources_ok else "degraded",
                "mode": settings.app_mode, "simulated": settings.simulated,
                "services": {"latest_state": "up" if cache_ok else "down",
                             "history": "up" if db_ok else "down"},
                "sources": source_health, "server_timestamp": epoch_ms()}

    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    async def socket_stream(websocket: WebSocket, alerts_only: bool = False):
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
                    await websocket.send_json({"type": "alerts", "alerts": await service.state.get_alerts()})
                else:
                    await websocket.send_json(await service.snapshot())

                async def sender():
                    while True:
                        try:
                            event = await asyncio.wait_for(queue.get(), timeout=1)
                        except TimeoutError:
                            payload = {"type": "heartbeat", "timestamp": epoch_ms()} if alerts_only else await service.snapshot()
                        else:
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
        except (WebSocketDisconnect, TimeoutError, RuntimeError):
            pass
        except Exception:
            log.exception("WebSocket stream interrupted")
            try:
                await websocket.close(code=1011)
            except RuntimeError:
                pass

    @app.websocket("/ws/prices")
    async def prices_socket(websocket: WebSocket):
        await socket_stream(websocket)

    @app.websocket("/ws/alerts")
    async def alerts_socket(websocket: WebSocket):
        await socket_stream(websocket, alerts_only=True)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


app = create_app()
