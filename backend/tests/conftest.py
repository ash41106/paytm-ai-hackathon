"""Test setup: an isolated temp SQLite DB (set before main/database are imported) and a TestClient."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

_TMP = tempfile.mkdtemp(prefix="pulse_test_")
os.environ["PULSE_DB_PATH"] = str(Path(_TMP) / "test.db")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402

MERCHANTS = ("kirana_ramesh", "electronics_priya", "fraud_vikram")


@pytest.fixture(scope="session")
def client():
    with TestClient(main.app) as c:
        yield c


@pytest.fixture()
def consented(client):
    for m in MERCHANTS:
        assert client.post("/api/consent/toggle", json={"subject_id": m, "action": "grant"}).status_code == 200
    return client


@pytest.fixture(autouse=True)
def _fresh_rate_limit_window():
    """All TestClient calls share one IP; the 100/min limiter is per-IP, so clear its window per test."""
    from security import RateLimitMiddleware
    for m in RateLimitMiddleware.instances:
        m.hits.clear()
    yield
