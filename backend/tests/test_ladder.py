"""F9 Credit Limit Ladder + carry-over polish (F4 demo review toggle, F6 standby wording)."""
from datetime import date, timedelta

import pytest

import database as db
import ladder_engine as le
import main

RISK = {"X-Role": "RISK_OFFICER"}
OK = lambda amt: True  # noqa: E731


def _weeks(pattern):
    return [{"from": "", "to": "", "collected_inr": 100.0 if ok else 0.0, "max_carry_inr": 0.0, "on_time": ok, "had_sales": True}
            for ok in pattern]


def _lad(weeks=(), **kw):
    args = dict(base_limit=50000, decision="AUTO_APPROVED", score=700, monthly_gmv=400000, weeks=_weeks(weeks),
                growth_pct=3.0, active_30=27, crunch_gap=0.0, refer=False, bureau_dpd=False, afford_ok=OK, econ_ok=OK)
    args.update(kw)
    return le.ladder(**args)


def test_rungs_amounts_and_progress_headline():
    r = _lad([True, True])
    assert r["current"]["name"] == "Entry" and r["current"]["amount_inr"] == 50000
    assert [x["amount_inr"] for x in r["rungs"]] == [50000, 55000, 65000, 75000]  # ×1.15/1.30/1.50, floor ₹5k
    assert r["next"]["name"] == "Trusted" and "2 more week(s) of on-time repayment → ₹55,000" in r["headline"]
    wk = next(c for c in r["next"]["criteria"] if c["id"] == "on_time_weeks")
    assert wk["current"] == 2 and wk["progress_pct"] == 50.0
    r2 = _lad([True] * 9)
    assert r2["current"]["name"] == "Proven" and r2["next"]["name"] == "Anchor"
    assert "score 720+" in r2["headline"] and "3 more week(s)" in r2["headline"]


def test_caps_policy_share_max_affordability_economics():
    r = _lad([True] * 12, monthly_gmv=150000, score=750, growth_pct=6)
    assert all(x["amount_inr"] <= 0.38 * 150000 for x in r["rungs"][1:])
    assert "policy share" in " ".join(r["rungs"][3]["capped_by"])
    r = _lad([True] * 12, score=750, growth_pct=6, afford_ok=lambda a: a <= 60000)
    assert r["rungs"][3]["amount_inr"] == 60000 and "affordability / economics" in r["rungs"][3]["capped_by"]
    big = _lad([True] * 12, base_limit=450000, monthly_gmv=5e6, score=750, growth_pct=6)
    assert big["rungs"][3]["amount_inr"] == 500000  # ₹5 lakh policy maximum


def test_freeze_and_downgrade_rules():
    f = _lad([True] * 5 + [False])
    assert f["status"] == "FROZEN" and "missed repayment week" in f["headline"] and f["current"]["name"] == "Entry"
    assert _lad([True] * 5, refer=True)["status"] == "FROZEN"
    assert _lad([True] * 5, crunch_gap=60000)["status"] == "FROZEN"
    d = _lad([True] * 4 + [False, True, False] + [True] * 5)
    assert d["status"] == "DOWNGRADED"
    assert _lad([True] * 9, bureau_dpd=True)["current"]["name"] == "Trusted"  # earned Proven, down one rung


def test_not_eligible_without_approval():
    assert not _lad(base_limit=0, decision="REJECTED_FRAUD")["eligible"]


def test_weeks_from_ledger_judgement():
    rows = [{"batch_date": f"2026-12-{i + 1:02d}", "net_settlement_inr": 1000.0, "deduction_inr": 100.0,
             "carried_forward_inr": 0.0} for i in range(12)]
    rows[8]["deduction_inr"] = 0.0
    rows[6:12] = [{**r, "deduction_inr": 0.0} for r in rows[6:12]]
    w = le.weeks_from_ledger(rows)
    assert [x["on_time"] for x in w] == [True, False] and le.streak(w) == 0


def test_endpoint_personas_and_policy_table(consented):
    db.reset_collections("electronics_priya")  # no repayment history yet: both start at Entry
    r = consented.get("/api/merchant/kirana_ramesh/ladder").json()
    assert r["eligible"] and r["current"]["amount_inr"] == 60000  # Entry = the approved policy limit
    assert all(x["amount_inr"] <= 0.38 * main._underwrite("kirana_ramesh")["features"]["monthly_gmv"] + 1 for x in r["rungs"])
    p = consented.get("/api/merchant/electronics_priya/ladder").json()
    assert p["current"]["amount_inr"] == 65000 and p["next"]["amount_inr"] > 65000
    assert not consented.get("/api/merchant/fraud_vikram/ladder").json()["eligible"]
    assert consented.get("/api/merchant/electronics_priya/ladder", headers={"Authorization": "Bearer x"}).status_code == 401
    t = consented.get("/api/risk/ladder-policy", headers=RISK).json()
    assert [x["name"] for x in t["rungs"]] == ["Entry", "Trusted", "Proven", "Anchor"]
    assert consented.get("/api/risk/ladder-policy").status_code == 403


def test_ladder_progress_from_real_collections(consented):
    db.reset_collections("electronics_priya")
    consented.post("/api/flex-edi/collections/run", json={"merchant_id": "electronics_priya"}, headers=RISK)
    p = consented.get("/api/merchant/electronics_priya/ladder").json()
    assert p["weeks"] and p["on_time_streak_weeks"] == le.streak(le.weeks_from_ledger(db.list_collections("electronics_priya")))
    db.reset_collections("electronics_priya")


# ---------------- carry-over polish ----------------
def test_demo_force_review_toggle(consented):
    assert consented.post("/api/risk/demo/force-review", json={"merchant_id": "kirana_ramesh", "on": True}).status_code == 403
    consented.post("/api/risk/demo/force-review", json={"merchant_id": "kirana_ramesh", "on": True}, headers=RISK)
    try:
        uw = main._underwrite("kirana_ramesh")
        assert uw["decision"] == "PENDING_REVIEW" and any("demo toggle" in e for e in uw["fraud"]["evidence"])
    finally:
        consented.post("/api/risk/demo/force-review", json={"merchant_id": "kirana_ramesh", "on": False}, headers=RISK)
    assert main._underwrite("kirana_ramesh")["decision"] == "AUTO_APPROVED"
    # a BLOCK is never softened by the toggle
    consented.post("/api/risk/demo/force-review", json={"merchant_id": "fraud_vikram", "on": True}, headers=RISK)
    assert main._underwrite("fraud_vikram")["decision"] == "REJECTED_FRAUD"
    consented.post("/api/risk/demo/force-review", json={"merchant_id": "fraud_vikram", "on": False}, headers=RISK)


def test_standby_wording_when_expected_need_is_zero():
    import forecast_engine as fe
    fc = {"crunch_detected": True, "crunch_gap_inr": 7000.0, "gap_point_inr": 0.0, "crunch_in_days": 6,
          "crunch_start": "2026-12-23", "crunch_end": "2026-12-25"}
    p = fe.offer_plan(fc, 60000, 10, 4000, False, True, None, 12, today=date(2026, 12, 18),
                      fit_fn=lambda a: {"lender_id": "hero_fincorp", "lender_name": "Hero", "apr_pct": 24.0})
    assert p["offer"]["default_option"] == "slow_only" and p["offer"]["headline"].startswith("No loan needed")
    assert "Standby bridge up to ₹7,000" in p["offer"]["headline"]
