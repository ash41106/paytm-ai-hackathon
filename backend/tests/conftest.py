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
SUBJECTS = MERCHANTS + ("consumer_arjun",)


def token_for(sub: str) -> str:
    from security import DEMO_USERS, issue_token
    u = DEMO_USERS[sub]
    return issue_token(sub, u["role"], u["merchant_id"])


def _infer_subject(url: str, body) -> str | None:
    import re
    m = re.search(r"/api/(?:merchant|kfs|consent/nudge|consent|forecast)/([a-z_]+)", url)
    if m and m.group(1) in SUBJECTS:
        return m.group(1)
    if isinstance(body, dict):
        for k in ("merchant_id", "user_id", "subject_id"):
            if body.get(k) in SUBJECTS:
                return body[k]
    m = re.search(r"[?&](?:user_id|merchant_id)=([a-z_]+)", url)
    return m.group(1) if m and m.group(1) in SUBJECTS else None


class AuthClient(TestClient):
    """Pre-F7 tests act as the data principal named in the request; `X-Role: RISK_OFFICER` maps to a real staff token
    (the server itself ignores X-Role). Pass an explicit Authorization header (or none via raw=True) to test auth."""

    _raw = False

    def get(self, url, *a, raw=False, **kw):
        self._raw = raw
        return super().get(url, *a, **kw)

    def post(self, url, *a, raw=False, **kw):
        self._raw = raw
        return super().post(url, *a, **kw)

    def request(self, method, url, *args, **kw):
        headers = dict(kw.pop("headers", None) or {})
        raw, self._raw = self._raw, False
        if raw:
            return super().request(method, url, *args, headers=headers, **kw)
        if not any(h.lower() == "authorization" for h in headers):
            role = headers.pop("X-Role", None)
            sub = "risk.officer.1" if role == "RISK_OFFICER" else (_infer_subject(str(url), kw.get("json")) or "kirana_ramesh")
            if sub:
                headers["Authorization"] = f"Bearer {token_for(sub)}"
        return super().request(method, url, *args, headers=headers, **kw)


@pytest.fixture(scope="session")
def client():
    with AuthClient(main.app) as c:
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
