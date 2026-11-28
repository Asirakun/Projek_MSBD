import hashlib
import hmac
import re
import secrets
import time
from collections import deque
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

COOKIE = "__Host-crosstick_session"
SESSION_SECONDS = 12 * 60 * 60
NO_STORE = {"Cache-Control": "no-store"}


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128, repr=False)


def password_digest(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000).hex()


def login_router(static_dir: Path, username: str, password_hash: str, secret: str) -> APIRouter:
    router = APIRouter(include_in_schema=False)
    enabled = bool(username and re.fullmatch(r"[0-9a-f]{32}:[0-9a-f]{64}", password_hash)
                   and re.fullmatch(r"[0-9a-f]{64}", secret))
    key = hmac.digest(secret.encode(), f"{username}\0{password_hash}".encode(), "sha256")
    attempts: deque[tuple[float, str]] = deque()

    def valid_session(request: Request) -> bool:
        token = request.cookies.get(COOKIE, "")
        if not re.fullmatch(r"[0-9]{1,12}\.[0-9a-f]{32}\.[0-9a-f]{64}", token):
            return False
        expiry, _, signature = token.split(".")
        expected = hmac.new(key, token.rsplit(".", 1)[0].encode(), "sha256").hexdigest()
        return int(expiry) > time.time() and hmac.compare_digest(signature, expected)

    def unavailable():
        return JSONResponse({"detail": "Login belum tersedia."}, 503, headers=NO_STORE)

    @router.get("/login")
    async def login_page(request: Request):
        if not enabled:
            return unavailable()
        if valid_session(request):
            return RedirectResponse("/", 303, headers=NO_STORE)
        return FileResponse(static_dir / "login.html", headers={
            **NO_STORE,
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        })

    @router.post("/auth/login")
    async def sign_in(request: Request, login: LoginInput):
        if not enabled:
            return unavailable()

        # The gateway replaces this header with the connecting client's IP.
        client_ip = request.headers.get("x-crosstick-client", "local")
        now = time.monotonic()
        while attempts and attempts[0][0] <= now - 60:
            attempts.popleft()
        if len(attempts) >= 30 or sum(ip == client_ip for _, ip in attempts) >= 8:
            return JSONResponse({"detail": "Terlalu banyak percobaan. Coba lagi dalam satu menit."},
                                429, headers={**NO_STORE, "Retry-After": "60"})
        attempts.append((now, client_ip))

        salt, expected = password_hash.split(":")
        actual = await run_in_threadpool(password_digest, login.password, bytes.fromhex(salt))
        if not (hmac.compare_digest(actual, expected) &
                hmac.compare_digest(login.username.encode(), username.encode())):
            return JSONResponse({"detail": "Nama pengguna atau kata sandi salah."}, 401, headers=NO_STORE)

        payload = f"{int(time.time()) + SESSION_SECONDS}.{secrets.token_hex(16)}"
        signature = hmac.new(key, payload.encode(), "sha256").hexdigest()
        response = Response(status_code=204, headers=NO_STORE)
        response.set_cookie(COOKIE, f"{payload}.{signature}", max_age=SESSION_SECONDS,
                            secure=True, httponly=True, samesite="lax", path="/")
        return response

    @router.get("/auth/session")
    async def verify_session(request: Request):
        if not enabled:
            return unavailable()
        if valid_session(request):
            return Response(status_code=204, headers=NO_STORE)
        if "text/html" in request.headers.get("accept", ""):
            return RedirectResponse("/login", 303, headers=NO_STORE)
        return JSONResponse({"detail": "Silakan masuk kembali."}, 401, headers=NO_STORE)

    @router.post("/auth/logout")
    async def sign_out():
        response = RedirectResponse("/login", 303, headers=NO_STORE)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax", path="/")
        return response

    return router
