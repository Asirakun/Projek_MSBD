from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.auth import COOKIE, login_router, password_digest

STATIC = Path(__file__).resolve().parents[1] / "dashboard" / "static"


def test_cloud_login_session_and_logout():
    password = "example-test-password"
    salt = bytes.fromhex("1d" * 16)
    password_hash = f"{salt.hex()}:{password_digest(password, salt)}"
    app = FastAPI()
    app.include_router(login_router(STATIC, "test-user", password_hash, "a3" * 32))

    with TestClient(app, base_url="https://crosstick.example", follow_redirects=False) as client:
        assert client.get("/auth/session").status_code == 401
        anonymous = client.get("/auth/session", headers={"Accept": "text/html"})
        assert (anonymous.status_code, anonymous.headers["Location"]) == (303, "/login")
        assert client.get("/login").headers["Cache-Control"] == "no-store"

        failed = client.post("/auth/login", json={"username": "test-user", "password": "wrong"})
        assert failed.status_code == 401
        assert "Set-Cookie" not in failed.headers

        signed_in = client.post("/auth/login", json={"username": "test-user", "password": password})
        assert signed_in.status_code == 204
        for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
            assert attribute in signed_in.headers["Set-Cookie"]
        assert "Domain=" not in signed_in.headers["Set-Cookie"]
        assert client.get("/auth/session").status_code == 204
        assert client.get("/login").headers["Location"] == "/"

        signed_out = client.post("/auth/logout")
        assert signed_out.headers["Location"] == "/login"
        assert client.get("/auth/session").status_code == 401
        client.cookies.set(COOKIE, "999999999999." + "1" * 32 + "." + "1" * 64)
        assert client.get("/auth/session").status_code == 401


def test_cloud_session_fails_closed_without_credentials():
    app = FastAPI()
    app.include_router(login_router(STATIC, "", "", ""))
    with TestClient(app) as client:
        assert client.get("/auth/session").status_code == 503
