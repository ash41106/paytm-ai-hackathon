"""F2 moment-of-need checkout credit: APR (XIRR), need detection, schedule, exposure, accept/KFS, declines."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import pandas as pd
import pytest
from data_generator import today as dg_today

import checkout_engine as ce
import database as db

U = "consumer_arjun"
TODAY = date(2026, 12, 18)
RO = {"X-Role": "RISK_OFFICER"}
BILLS = [("Electricity Bill", 12000), ("Flight Booking", 15500), ("Hospital", 20000)]


def ro_reset(client, user=U):
    """Maker-checker reset (F7): officer 1 requests, a different officer 2 approves."""
    from conftest import token_for
    r1 = client.post("/api/checkout/reset", json={"user_id": user}, headers={"Authorization": f"Bearer {token_for('risk.officer.1')}"})
    assert r1.status_code == 200 and r1.json()["status"] == "PENDING_SECOND_APPROVAL"
    return client.post("/api/checkout/reset", json={"user_id": user, "approval_id": r1.json()["approval_id"]},
                       headers={"Authorization": f"Bearer {token_for('risk.officer.2')}"})


@pytest.fixture()
def arjun(client):
    assert client.post("/api/consent/toggle", json={"subject_id": U, "action": "grant"}).status_code == 200
    assert ro_reset(client).status_code == 200
    yield client
    ro_reset(client)


def acc(client, *a, key=None, **kw):
    """Accept as the UI does (F2 re-audit): evaluate first, bind the shown KFS hash, one idempotency key per session."""
    import uuid
    ev = client.post("/api/checkout/evaluate", json=_body(*a, **{k: v for k, v in kw.items() if k != "kfs_acknowledged"})).json()
    h = (ev.get("offer") or {}).get("kfs_sha256") or "0" * 64
    return client.post("/api/checkout/accept", json=_body(*a, **kw, kfs_sha256=h, idempotency_key=key or uuid.uuid4().hex[:16]))


def _body(cat="Electricity Bill", amt=12000, **kw):
    return {"user_id": U, "merchant_category": cat, "checkout_amount": amt, **kw}


def _consumer(late_bills: int = 0, salary=(55000, 55000, 55000), salary_days=(1, 1, 1)) -> dict:
    """Programmatic consumer profile: monthly salary, rent and 3 bills; `late_bills` of them paid after the due date."""
    upi = "test.user@paytm"
    start = date(2026, 9, 1)
    rows, bills = [], []
    for m, (amt, sd) in enumerate(zip(salary, salary_days)):
        mstart = (start.replace(day=1) + timedelta(days=32 * m)).replace(day=1)
        rows.append((datetime(mstart.year, mstart.month, sd, 9), "acme.payroll@hdfcbank", upi, float(amt), "inflow"))
        rows.append((datetime(mstart.year, mstart.month, 3, 10), upi, "landlord.rent@okicici", 18000.0, "outflow"))
        due = mstart.replace(day=10)
        paid = due + timedelta(days=6) if m < late_bills else due - timedelta(days=4)
        rows.append((datetime(paid.year, paid.month, paid.day, 19), upi, "bescom.bill@paytm", 1800.0, "outflow"))
        bills.append(("bescom.bill@paytm", 1800.0, due, paid))
    df = pd.DataFrame(rows, columns=["ts", "payer", "payee", "amount", "kind"])
    df["ts"] = pd.to_datetime(df["ts"])
    return ce.build_profile(df, upi, pd.DataFrame(bills, columns=["biller", "amount", "due_date", "paid_date"]))


# ---------------- APR ----------------
def test_xirr_matches_excel_reference():
    flows = [(date(2008, 1, 1), -10000), (date(2008, 3, 1), 2750), (date(2008, 10, 30), 4250),
             (date(2009, 2, 15), 3250), (date(2009, 4, 1), 2750)]
    assert ce.xirr(flows) == pytest.approx(0.373362535, abs=1e-6)  # Microsoft's documented XIRR example


def test_apr_is_xirr_of_schedule_including_day0_and_fee():
    o = ce.build_offer(12000, 4800, 3, TODAY, salary_day=1)
    assert o["upfront_today_inr"] == 4000 and o["credit_amount_inr"] == 8000 and o["processing_fee_inr"] == 120
    flows = [(TODAY, -12000.0), (TODAY, 4000.0)] + [(date.fromisoformat(i["due"]), i["amount"]) for i in o["installments"][1:]]
    assert [i["due"] for i in o["installments"][1:]] == ["2027-01-02", "2027-02-02"]
    assert o["apr_pct"] == pytest.approx(round(ce.xirr(flows) * 100, 2))
    assert 15 < o["apr_pct"] < 25  # ~1.5% over ~1 month average life, NOT the old 9.12%
    assert o["kfs_summary"]["all_in_apr_pct"] == o["apr_pct"]
    assert o["headline"] == f"₹120.00 fee · all-in APR {o['apr_pct']}%"
    assert o["interest_inr"] == 0 and "interest_rate_pct" not in o  # no "0% interest" headline


def test_instalments_sum_and_bill_paid_in_full():
    for cat, amt in BILLS:
        o = ce.build_offer(amt, 4800, 3, TODAY, 1)
        assert sum(i["amount"] for i in o["installments"]) == pytest.approx(o["total_payable_inr"])
        assert o["total_payable_inr"] == pytest.approx(amt + o["processing_fee_inr"])
        assert o["upfront_today_inr"] + o["credit_amount_inr"] == pytest.approx(amt)  # bill paid in full today
        assert o["upfront_today_inr"] <= 4800 - 500  # day-0 never exceeds the balance minus the reserve
        assert o["balance_left_after_today_inr"] >= 500


# ---------------- need detection ----------------
def test_not_needed_when_balance_covers(arjun):
    r = arjun.post("/api/checkout/evaluate", json=_body(amt=4800)).json()
    assert r["decision"] == "NOT_NEEDED" and r["offer"] is None and not r["approved"] and r["shortfall_inr"] == 0
    r = arjun.post("/api/checkout/evaluate", json=_body(amt=1000)).json()
    assert r["decision"] == "NOT_NEEDED"
    res = acc(arjun, amt=1000, kfs_acknowledged=True)
    assert res.status_code == 409 and res.json()["detail"]["code"] == "NOT_NEEDED"


@pytest.mark.parametrize("cat,amt", BILLS)
def test_all_three_bills_approved_fresh_with_day0_within_balance(arjun, cat, amt):
    r = arjun.post("/api/checkout/evaluate", json=_body(cat, amt)).json()
    assert r["decision"] == "APPROVED", r["reasons"]
    assert r["available_balance"] == 4800  # from persona data, not the UI
    assert r["offer"]["installments"][0]["amount"] <= r["available_balance"]
    assert r["offer"]["credit_amount_inr"] >= r["shortfall_inr"]
    assert 0 < r["latency_ms"] < 150 and r["model_version"] == ce.MODEL_VERSION
    assert r["moment"]["user_segment"] == "Salaried UPI user" and r["moment"]["shortfall_inr"] == amt - 4800


def test_preapproved_line(arjun):
    r = arjun.get(f"/api/checkout/preapproved?user_id={U}").json()
    assert r["pre_approved"] and r["credit_line_inr"] == 27500 and r["line_available_inr"] == 27500
    assert r["available_balance"] == 4800 and r["latency_ms"] >= 0 and r["exposure"]["open_loans"] == 0


# ---------------- accept / KFS ----------------
def test_accept_requires_kfs_ack(arjun):
    assert arjun.post("/api/checkout/accept", json=_body(kfs_acknowledged=False)).status_code == 422
    assert arjun.post("/api/checkout/accept", json=_body()).status_code == 422  # field is mandatory
    assert db.open_consumer_loans(U) == []


def test_accept_creates_loan_and_audit(arjun):
    r = acc(arjun, kfs_acknowledged=True)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "SANCTIONED" and j["loan_id"].startswith("CHK-")
    assert j["cooling_off_ends"] == (dg_today() + timedelta(days=3)).isoformat()
    loans = db.open_consumer_loans(U)
    assert [l["loan_id"] for l in loans] == [j["loan_id"]]
    row = next(l for l in db.list_audit(20) if l["event_type"] == "CHECKOUT_CREDIT_SANCTIONED")
    assert row["details"]["loan_id"] == j["loan_id"] and row["consent_hash"] and "arjun.mehta@paytm" not in row["subject"]
    assert db.verify_chain()["valid"]


def test_idempotent_accept(arjun):
    a1, a2 = acc(arjun, kfs_acknowledged=True, key="demo-key-0001").json(), acc(arjun, kfs_acknowledged=True, key="demo-key-0001").json()
    assert a1["loan_id"] == a2["loan_id"] and a2["idempotent_replay"] and len(db.open_consumer_loans(U)) == 1


# ---------------- exposure ----------------
def test_exposure_reduces_line_and_balance_then_declines_with_counter_offer(arjun):
    assert acc(arjun, kfs_acknowledged=True).status_code == 200
    pre = arjun.get(f"/api/checkout/preapproved?user_id={U}").json()
    assert pre["line_available_inr"] == 27500 - 8000 and pre["available_balance"] == 800
    assert pre["exposure"]["existing_monthly_emi_inr"] == 4060
    r = arjun.post("/api/checkout/evaluate", json=_body("Flight Booking", 15500)).json()
    assert r["decision"] == "DECLINED" and r["signals"]["existing_monthly_emi"] == 4060
    assert [c["id"] for c in r["checks"] if not c["pass"]] == ["foir"]
    co = r["counter_offer"]
    assert co["type"] == "LONGER_SPLIT" and co["n_instalments"] > 3 and co["offer"]["installments"][0]["amount"] <= 800 - ce.reserve_for(800)
    # accepting the counter-offer works; then the line is nearly used up and the hospital bill gets a smaller-amount offer
    assert acc(arjun, "Flight Booking", 15500, n_instalments=co["n_instalments"],
                                                          kfs_acknowledged=True).status_code == 200
    r3 = arjun.post("/api/checkout/evaluate", json=_body("Hospital", 20000)).json()
    assert r3["decision"] == "DECLINED" and "exposure_cap" in [c["id"] for c in r3["checks"] if not c["pass"]]
    assert r3["counter_offer"] is None or r3["counter_offer"]["type"] == "SMALLER_AMOUNT"
    rej = acc(arjun, "Hospital", 20000, kfs_acknowledged=True)
    assert rej.status_code == 409 and rej.json()["detail"]["reasons"]
    assert sum(l["principal_inr"] for l in db.open_consumer_loans(U)) <= 27500


def test_concurrent_accepts_never_exceed_limits(arjun):
    with ThreadPoolExecutor(6) as ex:
        codes = list(ex.map(lambda _: acc(arjun, "Hospital", 20000, kfs_acknowledged=True).status_code,
                            range(6)))
    assert codes.count(200) == 1 and codes.count(409) == 5  # 2nd+ loan: line/FOIR exhausted, declined with reasons
    loans = db.open_consumer_loans(U)
    assert len(loans) == 1 and sum(l["principal_inr"] for l in loans) <= 27500


def test_reset_restores_demo_state(arjun):
    acc(arjun, kfs_acknowledged=True)
    assert ro_reset(arjun).json()["loans_removed"] == 1
    assert db.open_consumer_loans(U) == []


# ---------------- declines with other profiles ----------------
def test_late_bill_payer_declined_on_discipline_no_counter_offer():
    p = _consumer(late_bills=2)
    assert p["bill_pay_on_time_ratio"] == pytest.approx(1 / 3)
    r = ce.evaluate_profile(p, 4800, "Electricity Bill", 12000, [], TODAY)
    failed = [c["id"] for c in r["checks"] if not c["pass"]]
    assert r["decision"] == "DECLINED" and failed == ["bill_discipline"]
    assert r["counter_offer"] is None and r["max_eligible_inr"] == 0 and "due date" in r["reasons"][0]


def test_irregular_salary_declined():
    p = _consumer(salary=(55000, 21000, 70000), salary_days=(1, 14, 27))
    r = ce.evaluate_profile(p, 4800, "Electricity Bill", 12000, [], TODAY)
    assert r["decision"] == "DECLINED" and not next(c for c in r["checks"] if c["id"] == "salary_stability")["pass"]


def test_good_programmatic_profile_approved():
    assert ce.evaluate_profile(_consumer(), 4800, "Electricity Bill", 12000, [], TODAY)["decision"] == "APPROVED"


def test_category_line_decline_gives_smaller_amount():
    r = ce.evaluate_profile(_consumer(), 0, "Flight Booking", 60000, [], TODAY)
    assert r["decision"] == "DECLINED" and r["counter_offer"]["type"] == "SMALLER_AMOUNT"
    assert 0 < r["counter_offer"]["max_credit_inr"] <= 0.40 * 55000


# ---------------- security / validation ----------------
def test_consent_required(client):
    client.post("/api/consent/toggle", json={"subject_id": U, "action": "revoke"})
    try:
        assert client.post("/api/checkout/evaluate", json=_body()).status_code == 403
        assert client.get(f"/api/checkout/preapproved?user_id={U}").status_code == 403
        r = acc(client, kfs_acknowledged=True)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "DPDP_CONSENT_MISSING"
    finally:
        client.post("/api/consent/toggle", json={"subject_id": U, "action": "grant"})


@pytest.mark.parametrize("bad", [
    {"merchant_category": "Casino"}, {"checkout_amount": -5}, {"checkout_amount": 0}, {"n_instalments": 2},
    {"n_instalments": 12}, {"user_id": "kirana_ramesh"}, {"extra": 1},
])
def test_validation_422(arjun, bad):
    assert arjun.post("/api/checkout/evaluate", json={**_body(), **bad}).status_code == 422


def test_bad_idempotency_key_422(arjun):
    assert arjun.post("/api/checkout/accept", json=_body(kfs_acknowledged=True, idempotency_key="x")).status_code == 422


# ---------------- liquidity floor & amortisation ----------------
@pytest.mark.parametrize("bal", [4800, 960, 300, 0])
def test_day0_keeps_reserve(bal):
    o = ce.build_offer(20000, bal, 3, TODAY, 1)
    assert o["balance_left_after_today_inr"] == pytest.approx(ce.reserve_for(bal)) or o["upfront_today_inr"] == pytest.approx(20000 / 3)
    assert o["balance_left_after_today_inr"] >= min(500, 0.2 * bal) - 0.01
    if bal > 0:
        assert o["balance_left_after_today_inr"] > 0  # never ₹0 before payday
    assert o["upfront_today_inr"] + o["credit_amount_inr"] == pytest.approx(20000)


def test_outstanding_amortises_by_schedule():
    r = ce.evaluate_profile(_consumer(), 4800, "Electricity Bill", 12000, [], TODAY)
    loan = ce.new_loan_record(r, r["offer"], "h", None)
    d1, d2 = (date.fromisoformat(i["due"]) for i in loan["schedule"][1:])
    assert ce.exposure([loan], TODAY)["outstanding_principal_inr"] == loan["principal_inr"]
    mid = ce.exposure([loan], d1)
    assert mid["outstanding_principal_inr"] == pytest.approx(loan["principal_inr"] / 2, abs=0.05)
    assert mid["existing_monthly_emi_inr"] == loan["monthly_emi_inr"]
    end = ce.exposure([loan], d2)
    assert end["outstanding_principal_inr"] == pytest.approx(0, abs=0.01) and end["existing_monthly_emi_inr"] == 0 and end["open_loans"] == 0
    # the freed line is visible to the next decision
    later = ce.evaluate_profile(_consumer(), 4800, "Hospital", 20000, [loan], d2)
    assert later["exposure"]["line_available_inr"] == ce.credit_line(_consumer())


# ---------------- reset protection ----------------
def test_reset_forbidden_for_merchant_without_demo_mode(arjun, monkeypatch):
    monkeypatch.delenv("PULSE_DEMO_MODE", raising=False)
    assert arjun.post("/api/checkout/reset", json={"user_id": U}).status_code == 403


def test_reset_demo_mode_needs_consent(client, monkeypatch):
    monkeypatch.setenv("PULSE_DEMO_MODE", "1")
    client.post("/api/consent/toggle", json={"subject_id": U, "action": "revoke"})
    try:
        assert client.post("/api/checkout/reset", json={"user_id": U}).status_code == 403
    finally:
        client.post("/api/consent/toggle", json={"subject_id": U, "action": "grant"})
    assert client.post("/api/checkout/reset", json={"user_id": U}).status_code == 200


def test_reset_risk_officer_allowed_and_audited(client, monkeypatch):
    monkeypatch.delenv("PULSE_DEMO_MODE", raising=False)
    r = ro_reset(client)
    assert r.status_code == 200
    row = next(l for l in db.list_audit(10) if l["event_type"] == "CHECKOUT_DEMO_RESET")
    assert row["details"]["requested_by"] == "risk.officer.1" and row["details"]["approved_by"] == "risk.officer.2"


# ---------------- F2 re-audit ----------------
def test_kfs_hash_bound_at_accept(arjun):
    ev = arjun.post("/api/checkout/evaluate", json=_body()).json()
    h = ev["offer"]["kfs_sha256"]
    assert len(h) == 64 and "disbursal_basis" in ev["offer"]["kfs_summary"] and "UPI-Autopay" in ev["offer"]["kfs_summary"]["mandate"]
    bad = arjun.post("/api/checkout/accept", json=_body(kfs_acknowledged=True, kfs_sha256="a" * 64, idempotency_key="kfs-bad-0001"))
    assert bad.status_code == 409 and bad.json()["detail"]["code"] == "KFS_CHANGED" and db.open_consumer_loans(U) == []
    ok = arjun.post("/api/checkout/accept", json=_body(kfs_acknowledged=True, kfs_sha256=h, idempotency_key="kfs-ok-0001")).json()
    assert ok["kfs_sha256"] == h and ok["mandate"]["status"].startswith("REGISTERED") and ok["cic_reporting"]
    assert ok["mandate"]["max_debit_inr"] == max(i["amount"] for i in ok["schedule"][1:])


def test_idempotency_key_required_and_replays(arjun):
    h = arjun.post("/api/checkout/evaluate", json=_body()).json()["offer"]["kfs_sha256"]
    assert arjun.post("/api/checkout/accept", json=_body(kfs_acknowledged=True, kfs_sha256=h)).status_code == 422  # no key
    b = _body(kfs_acknowledged=True, kfs_sha256=h, idempotency_key="same-session-01")
    r1, r2 = arjun.post("/api/checkout/accept", json=b).json(), arjun.post("/api/checkout/accept", json=b).json()
    assert r1["loan_id"] == r2["loan_id"] and r2["idempotent_replay"] and len(db.open_consumer_loans(U)) == 1


def test_mandate_failure_creates_no_loan(arjun):
    h = arjun.post("/api/checkout/evaluate", json=_body()).json()["offer"]["kfs_sha256"]
    r = arjun.post("/api/checkout/accept", json=_body(kfs_acknowledged=True, kfs_sha256=h, idempotency_key="mandate-fail-1",
                                                      simulate_mandate_failure=True))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "MANDATE_FAILED" and db.open_consumer_loans(U) == []


def test_bureau_obligations_feed_foir():
    p = ce.profile_for(U)
    base = ce.evaluate_profile(p, 4800, "Electricity Bill", 12000, [], TODAY)
    heavy = ce.evaluate_profile(p, 4800, "Electricity Bill", 12000, [], TODAY,
                                bureau={"available": True, "existing_emi_inr": 15000})
    f0 = next(c for c in base["checks"] if c["id"] == "foir")
    f1 = next(c for c in heavy["checks"] if c["id"] == "foir")
    assert "not available in demo" in f0["check"] and f1["value"] > f0["value"] and not f1["pass"]
    assert heavy["decision"] == "DECLINED"


def test_salary_detection_fallback():
    df = ce.get_transactions(U).copy()
    me = ce.PERSONAS[U]["upi"]
    df.loc[df["payer"].str.contains("payroll"), "payer"] = "acme.corp@hdfcbank"  # employer handle without 'payroll'
    p = ce.build_profile(df, me, ce.bill_ledger(U))
    assert p["salary_credits"] >= 2 and p["avg_salary"] > 40000 and "recurring monthly credit" in p["salary_source"]
