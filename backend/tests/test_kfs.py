"""F5 KFS and the neutral multi-lender menu: limit cap, 600 floor, APR cap, badges/sort, cooling-off dates,
KFS hash binding, idempotent accept, Hindi labels, recovery/privacy fields and the sanction letter."""
from datetime import date, timedelta

import pytest
from data_generator import today as dg_today

import database
import kfs_engine as ke
import main
from scorecard_ml import apr_for

RISK = {"X-Role": "RISK_OFFICER"}


def _menu(mid, **kw):
    uw = main._underwrite(mid)
    return uw, ke.offer_menu(uw["score"]["score"], uw["limit"], apr_for(uw["score"]["score"]),
                             uw["features"]["cashflow_volatility_index"], uw["fraud"]["is_fraud_flagged"],
                             plan_for=main._plan_fn(mid), **kw)


@pytest.mark.parametrize("mid", ("kirana_ramesh", "electronics_priya"))
def test_principal_never_above_policy_limit(mid):
    uw, offers = _menu(mid)
    for o in offers:
        assert o["principal"] <= uw["limit"] and o["principal"] % 5000 == 0
        if o["counter_offer"]:
            assert "own credit approval" in o["counter_offer"]["text"]


def test_lender_cutoff_never_below_600():
    offers = ke.offer_menu(590, 50000, 30, 0.9, False)
    assert all(o["min_score"] >= 600 and not o["eligible"] for o in offers)


@pytest.mark.parametrize("mid", ("kirana_ramesh", "electronics_priya"))
def test_all_in_apr_cap_badges_and_neutral_sort(mid):
    _, offers = _menu(mid)
    el = [o for o in offers if o["eligible"]]
    assert el, "demo merchants keep at least one eligible lender"
    assert all(o["all_in_apr_pct"] <= 36.0 for o in el)
    assert [o["all_in_apr_pct"] for o in el] == sorted(o["all_in_apr_pct"] for o in el)
    assert offers[: len(el)] == el  # eligible first
    best = min(el, key=lambda o: (o["all_in_apr_pct"], o["total_cost_inr"]))
    assert "Lowest all-in APR" in best["badges"]
    assert "Lowest total cost" in min(el, key=lambda o: o["total_cost_inr"])["badges"]
    assert all(not o["badges"] for o in offers if not o["eligible"])
    for o in el:
        assert o["all_in_apr_pct"] == ke.all_in_apr(o["principal"], o["total_interest_inr"], o["processing_fee_inr"], o["tenure_days"])


def _removed_cap_fee():
    assert ke.cap_fee(10000, 100, 50, 90) == (50, False)
    fee, reduced = ke.cap_fee(10000, 700, 500, 90)
    assert reduced and ke.all_in_apr(10000, 700, fee, 90) <= 36.0
    assert ke.cap_fee(10000, 2000, 10, 90) is None


def test_cooling_off_dates(consented):
    k = consented.get("/api/kfs/kirana_ramesh/aditya_birla").json()
    t = dg_today()
    c = k["cooling_off"]
    assert c["ends_on"] == (t + timedelta(days=3)).isoformat()
    assert c["first_deduction_on"] == k["first_due_date"] == (t + timedelta(days=4)).isoformat()
    assert "nothing is deducted" in c["text"]


def test_kfs_hash_is_deterministic_and_lang_independent(consented):
    a = consented.get("/api/kfs/kirana_ramesh/hero_fincorp").json()
    b = consented.get("/api/kfs/kirana_ramesh/hero_fincorp").json()
    h = consented.get("/api/kfs/kirana_ramesh/hero_fincorp?lang=hi").json()
    assert a["kfs_sha256"] == b["kfs_sha256"] == h["kfs_sha256"] and len(a["kfs_sha256"]) == 64
    assert a["kfs_id"].endswith(a["kfs_sha256"][:10].upper())
    assert h["labels"]["title"].startswith("मुख्य") and h["translations"]["cooling_off"]
    assert consented.get("/api/kfs/kirana_ramesh/hero_fincorp?lang=fr").status_code == 422
    other = consented.get("/api/kfs/kirana_ramesh/hero_fincorp?flex_pct=8").json()
    assert other["kfs_sha256"] != a["kfs_sha256"]


def test_recovery_privacy_fields(consented):
    k = consented.get("/api/kfs/electronics_priya/aditya_birla").json()
    assert "8 am" in k["recovery"]["conduct"] and k["privacy_policy"]["lsp"].startswith("https://")
    assert k["loan"]["annual_percentage_rate_pct"] <= 36.0


def test_accept_binding_idempotency_and_sanction_letter(consented, client):
    m = "kirana_ramesh"
    database.cancel_sanctions(m)
    k = consented.get(f"/api/kfs/{m}/hero_fincorp").json()
    body = {"merchant_id": m, "lender_id": "hero_fincorp", "cooling_off_acknowledged": True}
    assert consented.post("/api/kfs/accept", json=body).status_code == 422                      # no hash
    r = consented.post("/api/kfs/accept", json={**body, "kfs_sha256": "a" * 64})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "KFS_CHANGED"
    r1 = consented.post("/api/kfs/accept", json={**body, "kfs_sha256": k["kfs_sha256"]}).json()
    assert r1["status"] == "SANCTIONED" and not r1["idempotent_replay"]
    assert r1["cooling_off_ends"] == (dg_today() + timedelta(days=3)).isoformat()
    sl = r1["sanction_letter"]
    assert sl["kfs_sha256"] == k["kfs_sha256"] and sl["principal_inr"] == k["loan"]["principal_inr"]
    assert "simulated" in r1["message"].lower()
    r2 = consented.post("/api/kfs/accept", json={**body, "kfs_sha256": k["kfs_sha256"]}).json()
    assert r2["idempotent_replay"] and r2["sanction_id"] == r1["sanction_id"]
    other = consented.get(f"/api/kfs/{m}/aditya_birla").json()
    r3 = consented.post("/api/kfs/accept", json={**body, "lender_id": "aditya_birla", "kfs_sha256": other["kfs_sha256"]}).json()
    assert r3["idempotent_replay"] and r3["sanction_id"] == r1["sanction_id"]  # one active sanction per merchant
    logs = consented.get("/api/risk/audit-logs", headers=RISK).json()["logs"]
    acc = [l for l in logs if l["event_type"] == "KFS_ACCEPTED"]
    assert acc and acc[0]["details"]["kfs_sha256"] == k["kfs_sha256"]
    assert consented.post("/api/kfs/reset", json={"merchant_id": m}).status_code == 403
    from conftest import token_for
    r1 = consented.post("/api/kfs/reset", json={"merchant_id": m}, headers=RISK).json()
    assert r1["status"] == "PENDING_SECOND_APPROVAL"
    same = consented.post("/api/kfs/reset", json={"merchant_id": m, "approval_id": r1["approval_id"]}, headers=RISK)
    assert same.status_code == 403  # the requester cannot approve its own request
    r2 = consented.post("/api/kfs/reset", json={"merchant_id": m, "approval_id": r1["approval_id"]},
                        headers={"Authorization": f"Bearer {token_for('risk.officer.2')}"}).json()
    assert r2["cancelled"] == 1 and r2["approved_by"] == "risk.officer.2"


# ---------------- round 2 ----------------
def test_fee_fixed_rate_reduced_and_max_flex(consented):
    _, offers = _menu("electronics_priya", plan_at=main._plan_at_fn("electronics_priya"))
    for o in [o for o in offers if o["eligible"]]:
        assert o["processing_fee_inr"] == round(o["principal"] * o["processing_fee_pct"] / 100 * 1.18, 2)  # fee fixed
        assert o["all_in_apr_pct"] <= 36.0 and o["apr_pct"] <= o["list_apr_pct"]
        assert o["max_flex_pct"] is not None
        if o["max_flex_pct"] < 15:
            r = consented.get(f"/api/kfs/electronics_priya/{o['lender_id']}?flex_pct={o['max_flex_pct'] + 0.5}")
            assert r.status_code == 409 and "all-in APR" in r.json()["detail"]
        k = consented.get(f"/api/kfs/electronics_priya/{o['lender_id']}?flex_pct={o['max_flex_pct']}").json()
        assert k["loan"]["annual_percentage_rate_pct"] <= 36.0 and k["loan"]["processing_fee_inr"] == o["processing_fee_inr"]
        if o["rate_reduced_for_apr_cap"]:
            assert "Lender's pricing" in k["loan"]["rate_note"]


def test_scenario_note_explains_worst_case_apr(consented):
    k = consented.get("/api/kfs/electronics_priya/aditya_birla").json()
    assert "TOTAL PAYABLE" in k["loan"]["scenario_note"] and "fixed fee over more days" in k["loan"]["scenario_note"]
    sc = k["loan"]["scenarios"]
    assert sc[2]["total_inr"] == max(s["total_inr"] for s in sc)


def test_analyze_prices_one_lender_and_shows_active_sanction(consented):
    m = "electronics_priya"
    database.cancel_sanctions(m)
    a = consented.get(f"/api/merchant/{m}/analyze").json()
    best = next(o for o in a["offers"] if "Lowest all-in APR" in o["badges"])
    assert a["priced_lender_id"] == best["lender_id"]
    assert a["flex_edi"]["inputs"]["apr_pct"] == best["apr_pct"] and a["flex_edi"]["inputs"]["principal"] == best["principal"]
    assert a["active_sanction"] is None
    k = consented.get(f"/api/kfs/{m}/{best['lender_id']}").json()
    assert k["loan"]["total_amount_payable_inr"] == a["flex_edi"]["total_repayable"]
    r = consented.post("/api/kfs/accept", json={"merchant_id": m, "lender_id": best["lender_id"],
                                                "cooling_off_acknowledged": True, "kfs_sha256": k["kfs_sha256"]})
    assert r.status_code == 200, r.text
    a2 = consented.get(f"/api/merchant/{m}/analyze").json()
    assert a2["active_sanction"]["kfs_id"] == k["kfs_id"]
    database.cancel_sanctions(m)
