import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from crypto.config import Settings


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        _env_file=None, app_mode="demo", demo_db_path=str(tmp_path / "test.sqlite3"),
        demo_interval_seconds=0.05, demo_seed_history=False,
        discrepancy_threshold=100, alert_cooldown_seconds=1,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client
