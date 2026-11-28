"""Test-only server launcher with a PID file for reliable Windows teardown."""

import json
import os
from pathlib import Path

import uvicorn

pid_file = Path(os.environ["BROWSER_TEST_PID_FILE"])
pid_file.parent.mkdir(parents=True, exist_ok=True)
pid_file.write_text(json.dumps({"pid": os.getpid(), "run": os.environ["BROWSER_TEST_RUN"]}), encoding="utf-8")
uvicorn.run("backend.app:app", host="127.0.0.1", port=8010)
