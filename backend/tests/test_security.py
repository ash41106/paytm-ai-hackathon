"""F7 security: JWT auth (X-Role ignored), IDOR, consent by the principal only, PII minimisation, maker-checker,
DPDP rights, audit checkpoints, rate limit per subject, headers, fail-closed secrets."""
import json

import pytest

import database as db
import security
from conftest import token_for

RAMESH, PRIYA = "kirana_ramesh", "electronics_priya"


def H(sub):
    return {"Authorization": f"Bearer {token_for(sub)}"}


def test_login_issues_verifiable_short_lived_token(client):
    r = client.post("/api/auth/login", json={"username": "risk.officer.1", "pin": "1234"}, raw=True)
    j = r.json()
    assert r.status_code == 200 and j["role"] == "RISK_OFFICER" and j["expires_in"] == 1800
    claims = security.decode_token(j["access_token"])
    assert claims["sub"] == "risk.officer.1" and claims["exp"] - claims["iat"] == 1800
    assert client.post("/api/auth/login", json={"username": "risk.officer.1", "pin": "0000"}, raw=True).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "pin": "1234"}, raw=True).status_code == 422
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {j['access_token']}"}, raw=True).json()["sub"] == "risk.officer.1"


def test_tampered_expired_and_alg_none_tokens_rejected(client):
    t = token_for(RAMESH)
    h, b, s = t.split(".")
    body = json.loads(security._unb64(b))
    forged = security._b64(json.dumps({**body, "role": "RISK_OFFICER"}).encode())
    assert security.decode_token(f"{h}.{forged}.{s}") is None
    none_head = security._b64(json.dumps({"alg": "none"}).encode())
    assert security.decode_token(f"{none_head}.{b}.") is None
    expired = security.issue_token(RAMESH, "MERCHANT", RAMESH, ttl=-1)
    assert client.get(f"/api/merchant/{RAMESH}/analyze", headers={"Authorization": f"Bearer {expired}"}, raw=True).status_code == 401


def test_forged_x_role_is_ignored(client):
    for path in ("/api/risk/audit-logs", "/api/risk/review-queue", "/api/risk/fraud-graph?merchant_id=fraud_vikram"):
        assert client.get(path, headers={"X-Role": "RISK_OFFICER"}, raw=True).status_code == 401           # anonymous
        assert client.get(path, headers={"X-Role": "RISK_OFFICER", **H(RAMESH)}, raw=True).status_code == 403  # merchant


def test_idor_blocked(client):
    client.post("/api/consent/toggle", json={"subject_id": PRIYA, "action": "grant"}, headers=H(PRIYA), raw=True)
    assert client.get(f"/api/merchant/{PRIYA}/analyze", headers=H(RAMESH), raw=True).status_code == 403
    assert client.get(f"/api/merchant/{PRIYA}/analyze", raw=True).status_code == 401
    assert client.get(f"/api/kfs/{PRIYA}/aditya_birla", headers=H(RAMESH), raw=True).status_code == 403
    assert client.post("/api/flex-edi/simulate", json={"merchant_id": PRIYA}, headers=H(RAMESH), raw=True).status_code == 403
    assert client.get("/api/checkout/preapproved?user_id=consumer_arjun", headers=H(RAMESH), raw=True).status_code == 403
    assert client.post("/api/kfs/accept", json={"merchant_id": PRIYA, "lender_id": "smfg_india", "cooling_off_acknowledged": True,
                                                "kfs_sha256": "0" * 64}, headers=H("risk.officer.1"), raw=True).status_code == 403
    assert client.get(f"/api/merchant/{PRIYA}/analyze", headers=H(PRIYA), raw=True).status_code == 200
    assert client.get(f"/api/merchant/{PRIYA}/analyze", headers=H("risk.officer.1"), raw=True).status_code == 200


def test_consent_only_by_principal_with_notice_artefact(client):
    body = {"subject_id": RAMESH, "action": "grant", "notice_version": "v2.1", "language": "hi", "channel": "soundbox"}
    assert client.post("/api/consent/toggle", json=body, headers=H(PRIYA), raw=True).status_code == 403
    assert client.post("/api/consent/toggle", json=body, headers=H("risk.officer.1"), raw=True).status_code == 403
    assert client.post("/api/consent/toggle", json=body, raw=True).status_code == 401
    assert client.post("/api/consent/toggle", json=body, headers=H(RAMESH), raw=True).status_code == 200
    with db._conn() as c:
        p = json.loads(c.execute("SELECT payload FROM consent_ledger WHERE subject_id=? ORDER BY id DESC LIMIT 1", (RAMESH,)).fetchone()[0])
    assert (p["notice_version"], p["notice_language"], p["channel"], p["actor"]) == ("v2.1", "hi", "soundbox", RAMESH)
    assert client.post("/api/consent/nudge", json={"subject_id": RAMESH, "action": "grant"}, headers=H(PRIYA), raw=True).status_code == 403


def test_pii_minimised(client):
    anon = client.get("/api/personas", raw=True).json()
    blob = json.dumps(anon)
    assert "@" not in blob and "+91" not in blob and all("pan" not in p and "mobile" not in p for p in anon)
    assert all(p["subject_token"].startswith("tok_") for p in anon)
    mine = client.get("/api/personas", headers=H(RAMESH), raw=True).json()
    assert [p for p in mine if p["id"] == RAMESH][0]["upi_masked"].count("***") == 1
    assert all("upi_masked" not in p for p in mine if p["id"] != RAMESH)
    client.post("/api/consent/toggle", json={"subject_id": PRIYA, "action": "grant"}, headers=H(PRIYA), raw=True)
    staff = client.get(f"/api/merchant/{PRIYA}/analyze", headers=H("risk.officer.1"), raw=True).json()["merchant"]
    assert "***" in staff["upi"] and "***" in staff["mobile"]


def test_maker_checker_for_resets_and_large_fraud_clear(client, monkeypatch):
    r1 = client.post("/api/kfs/reset", json={"merchant_id": RAMESH}, headers=H("risk.officer.1"), raw=True).json()
    assert r1["status"] == "PENDING_SECOND_APPROVAL"
    assert client.post("/api/kfs/reset", json={"merchant_id": RAMESH, "approval_id": r1["approval_id"]},
                       headers=H("risk.officer.1"), raw=True).status_code == 403
    assert client.post("/api/kfs/reset", json={"merchant_id": PRIYA, "approval_id": r1["approval_id"]},
                       headers=H("risk.officer.2"), raw=True).status_code == 404  # bound to its target
    ok = client.post("/api/kfs/reset", json={"merchant_id": RAMESH, "approval_id": r1["approval_id"]},
                     headers=H("risk.officer.2"), raw=True).json()
    assert ok["status"] == "DONE" and ok["approved_by"] == "risk.officer.2"
    assert client.post("/api/kfs/reset", json={"merchant_id": RAMESH, "approval_id": r1["approval_id"]},
                       headers=H("risk.officer.2"), raw=True).status_code == 409  # single use
    # fraud CLEAR above the threshold needs two officers; the reviewer is the token subject
    import main
    monkeypatch.setattr(main, "FOUR_EYES_CLEAR_ABOVE_INR", 1)
    with db._conn() as c:
        c.execute("DELETE FROM review_queue WHERE merchant_id = ? AND status = 'OPEN'", (PRIYA,))
    db.enqueue_review(PRIYA, "pr***cs@paytm", "fraud-graph-egonet-v2.0", 50.0, ["FG01: test"])
    case = next(c for c in db.list_reviews(50) if c["merchant_id"] == PRIYA and c["status"] == "OPEN")
    url = f"/api/risk/review-queue/{case['id']}/resolve"
    body = {"outcome": "CLEAR", "note": "Verified supplier invoices"}
    p = client.post(url, json=body, headers=H("risk.officer.1"), raw=True).json()
    assert p["status"] == "PENDING_SECOND_APPROVAL"
    done = client.post(url, json={**body, "approval_id": p["approval_id"]}, headers=H("risk.officer.2"), raw=True).json()
    assert done["outcome"] == "CLEAR" and db.latest_review_outcome(PRIYA)["reviewer"] == "risk.officer.2"


def test_dpdp_access_correction_erasure_and_purge(client):
    sub = "fraud_vikram"
    client.post("/api/consent/toggle", json={"subject_id": sub, "action": "grant"}, headers=H(sub), raw=True)
    d = client.get("/api/me/data", headers=H(sub), raw=True).json()
    assert d["subject_id"] == sub and d["consents"] and "***" in d["profile"]["upi"]
    assert client.get("/api/me/data", raw=True).status_code == 401
    c = client.post("/api/me/correct", json={"field": "city", "value": "Surat"}, headers=H(sub), raw=True).json()
    assert c["corrections"]["city"] == "Surat"
    assert client.post("/api/me/correct", json={"field": "upi", "value": "x"}, headers=H(sub), raw=True).status_code == 422
    rows_before = db.verify_chain()["rows"]
    e = client.post("/api/me/erase", headers=H(sub), raw=True).json()
    assert e["erased"]["corrections"] == 1 and db.is_erased(sub)
    assert client.get(f"/api/merchant/{sub}/analyze", headers=H("risk.officer.1"), raw=True).status_code == 410
    v = db.verify_chain()
    assert v["valid"] and v["rows"] > rows_before  # audit kept (pseudonymised) and extended, chain intact
    with db._conn() as cn:
        cn.execute("DELETE FROM erasures WHERE subject_id = ?", (sub,))  # restore the demo persona for other tests
    from datetime import datetime, timedelta, timezone
    assert set(db.retention_purge(datetime.now(timezone.utc) + timedelta(days=4000))) >= {"nudges", "nudge_consent"}
    assert client.post("/api/risk/retention/purge", headers=H(RAMESH), raw=True).status_code == 403


def test_audit_checkpoint_detects_full_rewrite(client, tmp_path, monkeypatch):
    monkeypatch.setattr(db, "CHECKPOINT_PATH", tmp_path / "cp.jsonl")
    cp = client.post("/api/risk/audit/checkpoint", headers=H("risk.officer.1"), raw=True).json()
    assert cp["hmac"] and (tmp_path / "cp.jsonl").exists()
    assert client.get("/api/risk/audit/verify", headers=H("risk.officer.1"), raw=True).json()["anchored"] is True
    # an attacker with DB access rewrites the WHOLE chain consistently (drop the triggers, recompute every hash)
    with db._conn() as c:
        c.execute("DROP TRIGGER IF EXISTS audit_no_update")
        rows = c.execute("SELECT * FROM audit_logs ORDER BY id").fetchall()
        prev = db.GENESIS
        for i, r in enumerate(rows):
            decision = "TAMPERED" if i == 0 else (r["decision"] or "")
            body = "|".join([r["decision_id"], r["event_type"], r["subject"], r["model_version"] or "",
                             str(r["score"] if r["score"] is not None else ""), decision, r["reason_codes"],
                             r["consent_hash"] or "", r["details"], r["created_at"], prev])
            h = db._sha(body)
            c.execute("UPDATE audit_logs SET decision=?, prev_hash=?, row_hash=? WHERE id=?", (decision, prev, h, r["id"]))
            prev = h
    v = client.get("/api/risk/audit/verify", headers=H("risk.officer.1"), raw=True).json()
    assert v["valid"] is True and v["anchored"] is False  # the chain alone cannot see it; the signed checkpoint does
    db.init_db()  # restore the append-only trigger


def test_rate_limit_keyed_by_subject(client):
    from security import RateLimitMiddleware
    m = RateLimitMiddleware.instances[-1]
    for _ in range(m.limit):
        assert client.get("/api/auth/me", headers=H(RAMESH), raw=True).status_code == 200
    assert client.get("/api/auth/me", headers=H(RAMESH), raw=True).status_code == 429
    assert client.get("/api/auth/me", headers=H(PRIYA), raw=True).status_code == 200  # another subject, same IP


def test_security_headers_and_fail_closed(client, monkeypatch):
    r = client.get("/api/health", raw=True)
    assert r.headers["Strict-Transport-Security"].startswith("max-age=") and r.headers["X-Frame-Options"] == "DENY"
    monkeypatch.delenv("PULSE_JWT_SECRET", raising=False)
    monkeypatch.setenv("PULSE_ENV", "production")
    with pytest.raises(RuntimeError):
        security._jwt_secret()
    assert client.post("/api/auth/login", json={"username": RAMESH, "pin": "1234"}, raw=True).status_code == 404


# ---------------- round 2 ----------------
def test_demo_secrets_are_random_per_process(monkeypatch):
    import subprocess
    import sys
    code = "import security, database; print(security.JWT_SECRET.hex(), security.TOKEN_SALT.hex(), database._audit_key().hex())"
    env = {k: v for k, v in __import__("os").environ.items() if k not in ("PULSE_JWT_SECRET", "PULSE_TOKEN_SALT", "PULSE_AUDIT_KEY")}
    outs = [subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                           cwd=str(__import__("pathlib").Path(security.__file__).parent)).stdout.split() for _ in range(2)]
    assert len(outs[0]) == 3 and all(len(x) == 64 for x in outs[0])
    assert all(a != b for a, b in zip(outs[0], outs[1]))           # different in every process
    src = open(security.__file__, encoding="utf-8").read()
    assert "not-for-production" not in src and "demo-salt" not in src  # no constant secret left in the source
    forged = security._b64(json.dumps({"alg": "HS256"}).encode())
    assert security.decode_token(forged + ".e30." + security._b64(b"x" * 32)) is None


def test_login_throttle_per_username_and_ip_progressive(client):
    user = "risk.officer.2"
    with db._conn() as c:
        c.execute("DELETE FROM login_attempts WHERE username LIKE ?", (user + "|%",))
    before = sum(1 for r in db.list_audit(500) if r["subject"] == user and r["event_type"] == "LOGIN_FAILED")
    codes = [client.post("/api/auth/login", json={"username": user, "pin": "9999"}, raw=True).status_code for _ in range(2)]
    assert codes == [401, 401]                                  # first failures: no delay
    third = client.post("/api/auth/login", json={"username": user, "pin": "9999"}, raw=True)
    assert third.status_code == 401 and "next attempt allowed in 2 s" in third.json()["detail"]
    blocked = client.post("/api/auth/login", json={"username": user, "pin": "1234"}, raw=True)  # even the right PIN waits
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) >= 1
    # an attacker on ANOTHER IP cannot lock the officer out: the throttle is per username + IP
    for _ in range(10):
        db.login_failed(user, "203.0.113.9")
    assert db.login_locked_until(user, "203.0.113.9") is not None and db.login_locked_until(user, "testclient") is not None
    assert db.login_locked_until(user, "198.51.100.7") is None   # the officer's own device is unaffected
    assert [db.throttle_delay_s(n) for n in (1, 2, 3, 4, 5, 20)] == [0, 0, 2, 4, 8, 900]
    failed = sum(1 for r in db.list_audit(500) if r["subject"] == user and r["event_type"] == "LOGIN_FAILED") - before
    assert failed <= 2  # coalesced (one per key per minute)
    assert client.post("/api/auth/login", json={"username": "risk.officer.1", "pin": "1234"}, raw=True).status_code == 200
    with db._conn() as c:
        c.execute("DELETE FROM login_attempts WHERE username LIKE ?", (user + "|%",))
    assert client.post("/api/auth/login", json={"username": user, "pin": "1234"}, raw=True).status_code == 200


def test_checkpoint_labelled_as_stub(client, tmp_path, monkeypatch):
    monkeypatch.setattr(db, "CHECKPOINT_PATH", tmp_path / "x.checkpoints.WORM-STUB.jsonl")
    cp = client.post("/api/risk/audit/checkpoint", headers=H("risk.officer.1"), raw=True).json()
    assert cp["storage"].startswith("STUB") and "Object Lock" in cp["storage"]
    assert "WORM-STUB" in db.CHECKPOINT_PATH.name or "WORM-STUB" in cp["export"]
