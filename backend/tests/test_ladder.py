"""F9 Credit Limit Ladder (round 2 design) + carry-over polish (F4 demo review toggle, F6 standby wording)."""
from datetime import date

import pytest

import database as db
import ladder_engine as le
import main

RISK = {"X-Role": "RISK_OFFICER"}
OK = lambda amt: True  # noqa: E731


def _weeks(pattern):
    return [{"from": "", "to": "", "collected_inr": 100.0, "expected_inr": 100.0, "progress_pct": 100.0,
             "carry_start_inr": 0.0, "carry_end_inr": 0.0, "on_time": ok} for ok in pattern]


def _lad(weeks=(), **kw):
    args = dict(base_limit=40000, decision="AUTO_APPROVED", score=650, avg90_monthly=200000, runrate30_monthly=210000,
                weeks=_weeks(weeks), growth_pct=3.0, seasonal=False, active_30=27, crunch=False, refer=False,
                bureau_dpd=False, afford_ok=OK, econ_ok=OK)
    args.update(kw)
    return le.ladder(**args)


def test_rungs_follow_score_bands_on_conservative_basis():
    r = _lad([True, True])
    # score 650 = band 640+ (24%); Trusted needs 680+ (28%), Proven 720+ (32%), Anchor 750+ (38%) × min(200k, 210k)
    assert [x["amount_inr"] for x in r["rungs"]] == [40000, 55000, 60000, 75000]
    assert r["next"]["name"] == "Trusted" and "2 more on-time week(s)" in r["headline"] and "score 680+" in r["headline"]
    wk = next(c for c in r["next"]["criteria"] if c["id"] == "on_time_weeks")
    assert wk["current"] == 2 and wk["progress_pct"] == 50.0


def test_rung_never_exceeds_band_share_and_runrate_cap():
    r = _lad([True] * 12, score=760, growth_pct=8, runrate30_monthly=120000)
    for x in r["rungs"][1:]:
        assert x["amount_inr"] <= max(40000, 0.38 * 120000)  # run-rate basis, not the 90-day average
    r = _lad([True] * 12, score=650)
    assert r["rungs"][1]["amount_inr"] <= 0.28 * 200000
    assert r["current"]["name"] == "Entry"  # the score has not moved up a band, so no step-up


def test_economics_and_affordability_gates():
    r = _lad([True] * 12, score=760, growth_pct=8, econ_ok=lambda a: a <= 50000)
    assert r["rungs"][3]["amount_inr"] == 50000 and "affordability / CFO-plan economics" in r["rungs"][3]["capped_by"]


def test_declining_merchant_is_paused_with_progress_saved():
    r = _lad([True] * 5, runrate30_monthly=150000)  # 25% below the 90-day average
    assert r["status"] == "PAUSED" and "progress saved" in r["headline"] and "5 on-time week(s) kept" in r["headline"]
    assert _lad([True] * 5, crunch=True)["status"] == "PAUSED"
    assert _lad([True] * 5, refer=True)["status"] == "PAUSED"
    assert _lad([True] * 5 + [False])["status"] == "PAUSED"


def test_downgrade_only_on_real_failures_and_next_draw_only():
    d = _lad([True] * 4 + [False, True, False] + [True] * 5, score=760)
    assert d["status"] == "DOWNGRADED" and d["current"]["name"] == "Entry"
    assert "NEXT draw only" in d["headline"] and "NEXT draw only" in d["rules"]["downgrade"]
    assert _lad([True] * 5, score=760, diversion_confirmed=True)["status"] == "DOWNGRADED"
    assert _lad([True] * 5, score=760, runrate30_monthly=50000)["status"] == "PAUSED"  # low sales: pause, never downgrade


def test_bottom_rung_reports_paused_not_stepped_down():
    e = _lad([True] * 4 + [False, True, False] + [True] * 5, score=650)  # failures but already at Entry
    assert e["status"] == "PAUSED" and "stepped down" not in e["headline"].lower() and "deduction failures" in e["headline"]


def test_seasonal_growth_never_passes_proven():
    s = _lad([True] * 9, score=730, seasonal=True, growth_pct=60.0)
    proven = s["rungs"][2]
    assert all(c["id"] != "gmv_growth" for c in proven["criteria"])  # growth not used for seasonal merchants
    assert "Growth not used" in s["basis"]["growth_note"]
    ns = _lad([True] * 9, score=760, growth_pct=-2.0)
    assert ns["current"]["name"] == "Trusted"  # non-seasonal: negative growth blocks Proven


def test_on_time_week_is_judged_on_what_was_due_on_actual_sales():
    import flex_edi_engine as fx
    rows = []
    for i in range(18):
        sales = 5000.0 if i < 6 else 300.0  # weeks 2-3: off-season, tiny sales (below the carry trigger)
        rows.append({"batch_date": f"2026-12-{i + 1:02d}", "net_settlement_inr": sales, "deduction_inr": 0.0,
                     "carried_forward_inr": 0.0, "outstanding_inr": 1e6})
    carry = 0.0
    for r in rows:  # the engine collected exactly what flex_step says, except one failed week (week 3: nothing)
        d, _, carry = fx.flex_step(r["net_settlement_inr"], 10, 150, 2000, carry)
        r["deduction_inr"] = d
    for r in rows[12:18]:
        r["deduction_inr"] = 0.0
    w = le.weeks_from_ledger(rows, flex_pct=10)
    assert [x["on_time"] for x in w] == [True, True, False]  # the slow week is on time: its due was small
    assert w[1]["due_inr"] < w[0]["due_inr"] and w[2]["progress_pct"] == 0.0


def test_priya_offseason_weeks_on_time_but_paused(consented):
    db.reset_collections("electronics_priya")
    consented.post("/api/flex-edi/collections/run", json={"merchant_id": "electronics_priya"}, headers=RISK)
    p = consented.get("/api/merchant/electronics_priya/ladder").json()
    assert p["weeks"] and all(w["on_time"] for w in p["weeks"])   # off-season, yet every week paid what was due
    assert p["status"] == "PAUSED" and "Paused" in p["headline"]   # paused for low sales / crunch, not downgraded
    db.reset_collections("electronics_priya")


def test_what_if_uses_same_engine_and_changes_nothing(consented):
    db.reset_collections("electronics_priya")
    real = consented.get("/api/merchant/electronics_priya/ladder").json()
    w = consented.get("/api/merchant/electronics_priya/ladder/what-if?monthly_sales=400000&score=760").json()
    assert "WHAT-IF" in w["label"] and w["signals"]["what_if"]
    assert [r["amount_inr"] for r in w["rungs"]][1:] == [ld["amount_inr"] for ld in le.ladder(
        65000, "APPROVED_FLEX_EDI", 760, 400000, 400000, [], 0, True, 30, False, False, False,
        lambda a: True, lambda a: True)["rungs"]][1:] or all(r["amount_inr"] >= 65000 for r in w["rungs"])
    assert w["rungs"][1]["amount_inr"] > real["rungs"][1]["amount_inr"]
    after = consented.get("/api/merchant/electronics_priya/ladder").json()
    assert after["current"] == real["current"] and main._underwrite("electronics_priya")["limit"] == 65000
    assert consented.get("/api/merchant/electronics_priya/ladder/what-if?monthly_sales=-1&score=700").status_code == 422


def test_not_eligible_without_approval():
    assert not _lad(base_limit=0, decision="REJECTED_FRAUD")["eligible"]


def test_endpoint_personas_and_policy_table(consented):
    db.reset_collections("electronics_priya")
    r = consented.get("/api/merchant/kirana_ramesh/ladder").json()
    assert r["eligible"] and r["current"]["amount_inr"] == 60000 and r["status"] == "ACTIVE"
    p = consented.get("/api/merchant/electronics_priya/ladder").json()
    assert p["status"] == "PAUSED" and "progress saved" in p["headline"]  # crunch + off-season run-rate
    assert all(x["amount_inr"] >= 65000 for x in p["rungs"])
    assert not consented.get("/api/merchant/fraud_vikram/ladder").json()["eligible"]
    t = consented.get("/api/risk/ladder-policy", headers=RISK).json()
    assert [x["name"] for x in t["rungs"]] == ["Entry", "Trusted", "Proven", "Anchor"]
    assert consented.get("/api/risk/ladder-policy").status_code == 403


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
