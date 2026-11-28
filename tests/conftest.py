import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from crypto.config import Settings


def pytest_configure(config):
    # Keep test databases on the project drive and avoid differing Windows TEMP ACLs.
    # Each invocation gets its own directory, including concurrent local/CI runs.
    if config.option.basetemp is None:
        temp_root = Path(__file__).resolve().parents[1] / ".data" / "pytest"
        temp_root.mkdir(parents=True, exist_ok=True)
        config.option.basetemp = str(temp_root / uuid.uuid4().hex)


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        _env_file=None, app_mode="demo", demo_db_path=str(tmp_path / "test.sqlite3"),
        demo_interval_seconds=0.05, demo_seed_history=False,
        discrepancy_threshold=100, alert_cooldown_seconds=1,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client
