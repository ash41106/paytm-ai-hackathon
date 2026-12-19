"""Self-serve accounts: mobile + OTP sign-up, MPIN login and reset, business onboarding, and the full credit flow
for a merchant who signed up in the app (not a seeded demo persona)."""
import itertools

import pytest

import data_generator
import database as db

_n = itertools.count(1)


def new_mobile() -> str:
    return f"98{next(_n):08d}"


def signup(client, mobile=None, name="Sunita Devi", mpin="4821"):
    mobile = mobile or new_mobile()
    otp = client.post("/api/auth/otp/send", json={"mobile": mobile}, raw=True).json()["dev_otp"]
    r = client.post("/api/auth/signup", json={"mobile": mobile, "otp": otp, "name": name, "mpin": mpin}, raw=True)
    assert r.status_code == 200, r.text
    j = r.json()
    return mobile, j["merchant_id"], {"Authorization": f"Bearer {j['access_token']}"}


def onboard(client, h, sales_band="1l_3l", category_key="kirana"):
    r = client.post("/api/onboarding/business", headers=h, raw=True, json={
        "business": "Sunita General Store", "category_key": category_key, "city": "Kanpur", "sales_band": sales_band})
    assert r.status_code == 200, r.text
    return r.json()


def test_otp_is_hashed_single_use_and_wrong_code_rejected(client):
    m = new_mobile()
    otp = client.post("/api/auth/otp/send", json={"mobile": m}, raw=True).json()["dev_otp"]
    with db._conn() as c:
        stored = c.execute("SELECT code_hash FROM otp_codes WHERE mobile = ?", (m,)).fetchone()["code_hash"]
    assert otp not in stored and len(stored) == 64
    wrong = "000000" if otp != "000000" else "111111"
    bad = client.post("/api/auth/signup", raw=True, json={"mobile": m, "otp": wrong, "name": "A B", "mpin": "1111"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "OTP_INVALID"
    assert client.post("/api/auth/signup", raw=True, json={"mobile": m, "otp": otp, "name": "A B", "mpin": "1111"}).status_code == 200
    # used once: the same code cannot create or reset again
    assert client.post("/api/auth/mpin/reset", raw=True, json={"mobile": m, "otp": otp, "mpin": "2222"}).status_code == 400


def test_otp_locks_after_five_wrong_tries(client):
    m = new_mobile()
    otp = client.post("/api/auth/otp/send", json={"mobile": m}, raw=True).json()["dev_otp"]
    wrong = "000000" if otp != "000000" else "111111"
    for _ in range(5):
        client.post("/api/auth/signup", raw=True, json={"mobile": m, "otp": wrong, "name": "A B", "mpin": "1111"})
    r = client.post("/api/auth/signup", raw=True, json={"mobile": m, "otp": otp, "name": "A B", "mpin": "1111"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "OTP_LOCKED"


def test_invalid_mobile_and_duplicate_signup(client):
    assert client.post("/api/auth/otp/send", json={"mobile": "12345"}, raw=True).status_code == 422
    assert client.post("/api/auth/otp/send", json={"mobile": "5876543210"}, raw=True).status_code == 422  # must start 6-9
    m, _, _ = signup(client)
    r = client.post("/api/auth/otp/send", json={"mobile": m}, raw=True)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ACCOUNT_EXISTS"


def test_dev_otp_never_returned_in_production(client, monkeypatch):
    monkeypatch.setenv("PULSE_ENV", "production")
    j = client.post("/api/auth/otp/send", json={"mobile": new_mobile()}, raw=True).json()
    assert j["sent"] is True and "dev_otp" not in j


def test_mpin_is_hashed_login_works_and_wrong_mpin_throttles(client):
    m, mid, _ = signup(client, mpin="4821")
    with db._conn() as c:
        row = c.execute("SELECT mpin_hash FROM app_users WHERE mobile = ?", (m,)).fetchone()
    assert "4821" not in row["mpin_hash"]
    ok = client.post("/api/auth/login-mobile", raw=True, json={"mobile": m, "mpin": "4821"})
    assert ok.status_code == 200 and ok.json()["merchant_id"] == mid and ok.json()["role"] == "MERCHANT"
    codes = [client.post("/api/auth/login-mobile", raw=True, json={"mobile": m, "mpin": "0000"}).status_code for _ in range(6)]
    assert codes[0] == 401 and 429 in codes  # progressive delay, per number + IP


def test_mpin_reset_with_otp(client):
    m, _, _ = signup(client, mpin="4821")
    otp = client.post("/api/auth/otp/send", json={"mobile": m, "purpose": "reset"}, raw=True).json()["dev_otp"]
    assert client.post("/api/auth/mpin/reset", raw=True, json={"mobile": m, "otp": otp, "mpin": "7777"}).status_code == 200
    assert client.post("/api/auth/login-mobile", raw=True, json={"mobile": m, "mpin": "7777"}).status_code == 200
    assert client.post("/api/auth/login-mobile", raw=True, json={"mobile": m, "mpin": "4821"}).status_code == 401
    assert client.post("/api/auth/otp/send", raw=True, json={"mobile": new_mobile(), "purpose": "reset"}).status_code == 404


def test_full_credit_flow_for_a_signed_up_merchant(client):
    _, mid, h = signup(client)
    # before linking a business there is no data to score
    assert client.get(f"/api/merchant/{mid}/analyze", headers=h, raw=True).status_code == 422
    me = client.get("/api/auth/me", headers=h, raw=True).json()
    assert me["account"]["onboarded"] is False
    onboard(client, h)
    assert client.get("/api/auth/me", headers=h, raw=True).json()["account"]["onboarded"] is True
    # DPDP: still blocked until the merchant consents
    assert client.get(f"/api/merchant/{mid}/analyze", headers=h, raw=True).status_code == 403
    assert client.post("/api/consent/toggle", headers=h, raw=True,
                       json={"subject_id": mid, "action": "grant", "language": "hi"}).status_code == 200
    a = client.get(f"/api/merchant/{mid}/analyze", headers=h, raw=True)
    assert a.status_code == 200
    assert 300 <= a.json()["scorecard"]["score"] <= 900
    for path in (f"/api/merchant/{mid}/forecast", f"/api/merchant/{mid}/ladder", f"/api/kfs/{mid}/hero_fincorp?lang=hi"):
        assert client.get(path, headers=h, raw=True).status_code == 200, path
    assert client.post("/api/flex-edi/simulate", headers=h, raw=True, json={"merchant_id": mid}).status_code == 200


def test_signed_up_merchant_cannot_read_anyone_else(client):
    _, mid_a, ha = signup(client)
    _, mid_b, hb = signup(client)
    onboard(client, ha)
    onboard(client, hb)
    assert client.get(f"/api/merchant/{mid_b}/analyze", headers=ha, raw=True).status_code == 403
    assert client.get("/api/merchant/kirana_ramesh/analyze", headers=ha, raw=True).status_code == 403
    assert client.post("/api/consent/toggle", headers=ha, raw=True,
                       json={"subject_id": mid_b, "action": "grant"}).status_code == 403


def test_sales_band_drives_the_history_and_is_deterministic(client):
    _, small, hs = signup(client)
    _, big, hb = signup(client)
    onboard(client, hs, sales_band="lt50k")
    onboard(client, hb, sales_band="3l_10l")
    s_small = data_generator.daily_settlements(small).sum()
    s_big = data_generator.daily_settlements(big).sum()
    assert s_big > 5 * s_small
    data_generator.get_transactions.cache_clear()
    assert data_generator.daily_settlements(small).sum() == pytest.approx(s_small)


def test_business_fields_reject_markup(client):
    _, _, h = signup(client)
    r = client.post("/api/onboarding/business", headers=h, raw=True, json={
        "business": "<script>x</script>", "category_key": "kirana", "city": "Kanpur", "sales_band": "1l_3l"})
    assert r.status_code == 422


def test_demo_persona_cannot_link_a_business(client):
    from conftest import token_for
    r = client.post("/api/onboarding/business", headers={"Authorization": f"Bearer {token_for('kirana_ramesh')}"}, raw=True,
                    json={"business": "X Store", "category_key": "kirana", "city": "Kanpur", "sales_band": "1l_3l"})
    assert r.status_code == 403
