"""F3 Flex-EDI vs Fixed-EDI: independent recomputation, edge cases, validation and cross-surface consistency."""
import pytest

import flex_edi_engine as fx
import main
from data_generator import daily_settlements

PERSONAS = ("kirana_ramesh", "electronics_priya", "fraud_vikram")


def _sim(mid, **kw):
    return main._flex(mid, main._underwrite(mid), **kw)


def _hist(mid):
    return [float(x) for x in daily_settlements(mid).values]


# ---------------- independent recomputation from the API's daily rows ----------------
def test_bounce_charge_constant():
    assert fx.BOUNCE_CHARGE == 236.0 == round(200 * 1.18, 2)


@pytest.mark.parametrize("mid", PERSONAS)
def test_bounces_fees_and_stress_days_recomputed(mid):
    sim = _sim(mid)
    rows, edi, s = sim["daily"], sim["fixed_edi"], sim["summary"]
    assert len(rows) == 30
    bounces = sum(1 for r in rows if r["settlement"] < edi)
    assert s["fixed_bounces"] == bounces and s["flex_bounces"] == 0
    assert s["penalties_saved_inr"] == pytest.approx(bounces * 236.0, abs=0.01)
    pos = sorted(r["settlement"] for r in rows if r["settlement"] > 0)
    need = round(0.85 * pos[len(pos) // 2], 2)
    assert s["stress_need_inr"] == pytest.approx(need, abs=0.01)
    take_f = [r["fixed_deduction"] + (236 if r["fixed_bounce"] else 0) for r in rows]
    fixed_stress = sum(1 for r, t in zip(rows, take_f) if r["settlement"] >= need and r["settlement"] - t < need)
    flex_stress = sum(1 for r in rows if r["settlement"] >= need and r["settlement"] - r["flex_deduction"] < need)
    assert (s["fixed_stress_days"], s["flex_stress_days"]) == (fixed_stress, flex_stress)
    assert s["stress_days_avoided"] == fixed_stress - flex_stress
    assert s["stress_days_avoided_pct"] == pytest.approx((fixed_stress - flex_stress) / 30 * 100, abs=0.05)
    assert "same test for both plans" in s["stress_day_definition"]
    assert "merchant_survival_uplift_pct" not in s


def _independent_flex(cash_list, pct, floor, cap, total):
    """Re-implementation of the documented rule, written separately from the engine."""
    out, carry, deds, carried = total, 0.0, [], 0.0
    for c in cash_list:
        if c <= 0:
            d = 0.0
        else:
            take = min(cap, c * pct / 100)
            if take < min(floor, cap):
                carry += min(floor, cap) - take
                carried += min(floor, cap) - take
                d = take
            else:
                share = int(pct * 12.5 + 1e-9) / 10  # 1.25 x pct, rounded down to 1 dp
                extra = min(carry, max(0.0, min(cap, c * share / 100) - take))
                carry -= extra
                d = take + extra
        d = min(d, out)
        out -= d
        deds.append(d)
    return deds, carried


@pytest.mark.parametrize("mid", PERSONAS)
def test_flex_rows_match_independent_rule(mid):
    sim = _sim(mid)
    i = sim["inputs"]
    cash = [r["settlement"] for r in sim["daily"]]
    deds, carried = _independent_flex(cash, i["flex_pct"], i["floor"], i["cap"], sim["total_repayable"])
    assert [r["flex_deduction"] for r in sim["daily"]] == pytest.approx(deds, abs=0.01)
    assert sim["summary"]["flex_carried_forward_inr"] == pytest.approx(carried, abs=0.02)
    for r in sim["daily"]:
        if r["settlement"] > 0:  # never above cap, never above max share of the day's sales, never above the cash
            assert r["flex_deduction"] <= i["cap"] + 1e-6
            assert r["flex_deduction"] <= r["settlement"] * sim["max_share_pct"] / 100 + 0.01


# ---------------- zero-sales days, slow days and carry-forward ----------------
def test_zero_sales_day_takes_nothing_and_owes_nothing():
    d, short, carry = fx.flex_step(0, 10, 150, 2000, carry=50)
    assert (d, short, carry) == (0.0, 0.0, 50)


def test_slow_day_takes_only_pct_and_carries_the_gap_without_penalty():
    d, short, carry = fx.flex_step(100, 10, 150, 2000, carry=0)
    assert d == pytest.approx(10.0) and short == pytest.approx(140.0) and carry == pytest.approx(140.0)
    # a good day catches up, but never above 1.25 x 10% of that day's sales
    d2, short2, carry2 = fx.flex_step(4000, 10, 150, 2000, carry=carry)
    assert short2 == 0 and d2 == pytest.approx(500.0) and carry2 == pytest.approx(40.0)
    assert fx.max_share_pct(12.5) == 15.6 and fx.max_share_pct(8.5) == 10.6 and fx.max_share_pct(15) == 18.7
    # and never above the daily cap
    d3, _, _ = fx.flex_step(30000, 10, 150, 2000, carry=1000)
    assert d3 == 2000


def test_engine_with_zero_and_slow_days():
    hist = [0, 100, 3000, 0, 5000] * 20
    sim = fx.simulate(hist, 20000, 24, flex_pct=10)
    rows = sim["daily"]
    assert all(r["flex_deduction"] == 0 for r in rows if r["settlement"] == 0)
    assert all(r["flex_deduction"] <= 0.1 * r["settlement"] + 1e-6 for r in rows if r["flex_shortfall"])
    assert sim["summary"]["flex_subfloor_days"] == sum(r["flex_shortfall"] for r in rows) > 0
    assert sim["summary"]["flex_carried_forward_inr"] > 0
    charter = {c["id"]: c for c in sim["trust_charter"]}
    assert all(c["verified"] for c in charter.values())


def test_all_zero_settlements_hits_max_and_prices_conversion():
    sim = fx.simulate([0.0] * 90, 50000, 24, flex_pct=10)
    assert sim["hits_max_tenure"] is True
    mt = sim["max_tenure"]
    assert mt["residual_inr"] == pytest.approx(fx.total_repayable(50000, 24, 180))
    assert mt["conversion_interest_inr"] == pytest.approx(mt["residual_inr"] * 0.24 * 30 / 365, abs=0.01)
    assert mt["conversion_edi_inr"] == pytest.approx((mt["residual_inr"] + mt["conversion_interest_inr"]) / 30, abs=0.01)
    assert sim["tenure"]["expected_days"] == 180 + 30
    assert sim["total_repayable"] == pytest.approx(fx.total_repayable(50000, 24, 180) + mt["conversion_interest_inr"], abs=0.01)
    assert "NOT repay" in sim["tenure"]["note"] and "~" not in sim["tenure"]["note"]


def test_ramesh_low_pct_hits_max_tenure_with_priced_conversion(consented):
    r = consented.post("/api/flex-edi/simulate", json={"merchant_id": "kirana_ramesh", "flex_pct": 5}).json()
    assert r["hits_max_tenure"] and r["max_tenure"]["residual_inr"] > 0
    assert r["max_tenure"]["conversion_edi_inr"] > 0 and r["tenure"]["expected_days"] == 210
    c = r["cost_comparison"]["flex"]
    assert c["total"] == r["total_repayable"] == r["tenure"]["expected_total_repayable"]
    assert c["interest"] == pytest.approx(fx.total_repayable(60000, r["inputs"]["apr_pct"], 180) - 60000
                                          + r["max_tenure"]["conversion_interest_inr"], abs=0.02)


def test_small_loan_repaid_inside_window_then_no_more_deductions():
    hist = _hist("kirana_ramesh")
    sim = fx.simulate(hist, 1000, 24, flex_pct=10)
    rows = sim["daily"]
    k = next(i for i, r in enumerate(rows) if r["flex_outstanding"] == 0)
    assert all(r["flex_deduction"] == 0 for r in rows[k + 1:])
    assert sum(r["flex_deduction"] for r in rows) == pytest.approx(sim["total_repayable"], abs=0.02)
    assert sim["hits_max_tenure"] is False


# ---------------- one source of truth for the amount repayable ----------------
@pytest.mark.parametrize("mid", ("kirana_ramesh", "electronics_priya"))
def test_flex_balance_starts_from_expected_total(mid):
    sim = _sim(mid)
    first = sim["daily"][0]
    total = sim["tenure"]["expected_total_repayable"]
    assert first["flex_outstanding"] + first["flex_deduction"] == pytest.approx(total, abs=0.01)
    assert sim["total_repayable"] == total == sim["cost_comparison"]["flex"]["total"]
    assert first["fixed_outstanding"] + first["fixed_deduction"] == pytest.approx(sim["fixed_total_repayable"], abs=0.01)
    cc = sim["cost_comparison"]
    for side in ("fixed", "flex"):
        c = cc[side]
        assert c["total"] == pytest.approx(c["principal"] + c["interest"] + c["expected_bounce_charges"], abs=0.01)
    assert cc["flex_saves_inr"] == pytest.approx(cc["fixed"]["total"] - cc["flex"]["total"], abs=0.01)


def test_total_cost_consistent_across_sim_kfs_and_analyze(consented):
    # the analyze payload is built from exactly these calls (main.analyze); calling them directly keeps the audit
    # log untouched for the audit-dedupe test
    import kfs_engine
    from scorecard_ml import apr_for
    uw = main._underwrite("kirana_ramesh")
    offers = kfs_engine.offer_menu(uw["score"]["score"], uw["limit"], apr_for(uw["score"]["score"]),
                                   uw["features"]["cashflow_volatility_index"], uw["fraud"]["is_fraud_flagged"],
                                   plan_for=main._plan_fn("kirana_ramesh"))
    a = {"offers": offers, "flex_edi": main._flex("kirana_ramesh", uw)}
    for o in [o for o in a["offers"] if o["eligible"]]:
        k = consented.get(f"/api/kfs/kirana_ramesh/{o['lender_id']}").json()
        sim = consented.post("/api/flex-edi/simulate", json={
            "merchant_id": "kirana_ramesh", "principal": o["principal"], "apr_pct": o["apr_pct"]}).json()
        loan = k["loan"]
        assert loan["expected_tenure_days"] == sim["tenure"]["expected_days"] == o["tenure_days"]
        assert loan["total_interest_inr"] == sim["tenure"]["expected_interest_inr"] == o["total_interest_inr"]
        assert loan["total_amount_payable_inr"] == sim["total_repayable"] == sim["cost_comparison"]["flex"]["total"]
        assert k["repayment"]["flex_edi_pct"] == sim["default_flex_pct"]
        assert [c["id"] for c in k["trust_charter"]] == [c["id"] for c in sim["trust_charter"]]
    # analyze's embedded sim is the same engine output as the endpoint
    sim = consented.post("/api/flex-edi/simulate", json={"merchant_id": "kirana_ramesh"}).json()
    assert a["flex_edi"]["total_repayable"] == sim["total_repayable"]


def test_kfs_with_low_pct_discloses_max_tenure_conversion(consented):
    loan = consented.get("/api/kfs/kirana_ramesh/aditya_birla?flex_pct=5").json()["loan"]
    assert loan["hits_max_tenure"] is True and loan["max_tenure_conversion"]["conversion_edi_inr"] > 0
    assert loan["total_amount_payable_inr"] == pytest.approx(loan["principal_inr"] + loan["total_interest_inr"], abs=0.01)


# ---------------- Ramesh carry-over: avg flex <= fixed EDI ----------------
def test_ramesh_default_avg_flex_not_above_fixed_edi():
    sim = _sim("kirana_ramesh")
    assert sim["calibration_rule"] == "avg_le_edi"
    assert sim["avg_flex_deduction"] <= sim["fixed_edi"]
    assert sim["avg_flex_deduction"] == pytest.approx(sim["total_repayable"] / sim["tenure"]["expected_days"], abs=0.01)
    assert sim["vs_fixed"]["flex_avg_le_edi"] is True
    assert sim["cost_comparison"]["flex"]["total"] < sim["cost_comparison"]["fixed"]["total"]


@pytest.mark.parametrize("mid", ("kirana_ramesh", "electronics_priya"))
def test_default_is_largest_pct_with_tenure_at_least_stated(mid):
    sim = _sim(mid)
    p, h, i = sim["default_flex_pct"], _hist(mid), sim["inputs"]
    assert fx.expected_tenure(h, i["principal"], i["apr_pct"], p) >= fx.TARGET_TENURE_DAYS
    assert fx.expected_tenure(h, i["principal"], i["apr_pct"], p + 0.5) < fx.TARGET_TENURE_DAYS


def test_fast_payer_gets_disclosure_when_avg_exceeds_edi():
    sim = fx.simulate([20000.0] * 90, 30000, 20)  # even 5% repays well inside 90 days
    assert sim["calibration_rule"] == "fast_payer" and sim["inputs"]["flex_pct"] == 5
    v = sim["vs_fixed"]
    assert v["diff_per_day"] > 0 and "more than the fixed EDI" in v["text"] and "less" in v["text"]


# ---------------- consistent windows ----------------
@pytest.mark.parametrize("mid", PERSONAS)
def test_days_to_repay_same_basis(mid):
    sim = _sim(mid)
    h = _hist(mid)
    edi = sim["fixed_edi"]
    paid = t = b = 0
    while paid < 90:
        if h[t % len(h)] >= edi:
            paid += 1
        else:
            b += 1
        t += 1
    cc = sim["cost_comparison"]
    assert cc["fixed"]["days_to_repay"] == t == sim["summary"]["fixed_days_to_repay"]
    assert cc["fixed"]["expected_bounce_charges"] == pytest.approx(b * 236, abs=0.01)
    assert sim["summary"]["flex_days_to_repay"] == sim["tenure"]["expected_days"]
    assert "last 30 days" in sim["backtest"]["label"]


def test_priya_demo_story():
    sim = _sim("electronics_priya")
    assert sim["summary"]["fixed_bounces"] >= 6 and sim["summary"]["flex_bounces"] == 0
    assert sim["cost_comparison"]["flex_saves_inr"] > 0


def test_vikram_hypothetical_apr_clamped_to_bounds():
    sim = _sim("fraud_vikram")
    assert sim["hypothetical"] and 10 <= sim["inputs"]["apr_pct"] <= 36


# ---------------- Trust Charter ----------------
@pytest.mark.parametrize("mid", ("kirana_ramesh", "electronics_priya"))
def test_trust_charter_items_and_proofs(mid):
    sim = _sim(mid)
    ids = [c["id"] for c in sim["trust_charter"]]
    assert ids == ["zero_sales", "daily_cap", "max_share", "no_penal", "no_compounding", "prepay_free"]
    assert all(c["verified"] and c["proof"] for c in sim["trust_charter"])
    cap = next(c for c in sim["trust_charter"] if c["id"] == "daily_cap")
    assert f"₹{sim['inputs']['cap']:,.0f}" in cap["title"]


# ---------------- validation and bounds ----------------
@pytest.mark.parametrize("body,code", [
    ({"floor": 1000, "cap": 500}, 422),
    ({"floor": 800, "cap": 700}, 422),
    ({"floor": 500, "cap": 500}, 200),
    ({"flex_pct": 4.9}, 422),
    ({"flex_pct": 15.1}, 422),
    ({"flex_pct": 5}, 200),
    ({"flex_pct": 15}, 200),
    ({"floor": -1}, 422),
    ({"floor": 1001}, 422),
    ({"cap": 499}, 422),
    ({"cap": 10001}, 422),
    ({"principal": 0}, 422),
    ({"principal": 500001}, 422),
    ({"apr_pct": 9.9}, 422),
    ({"apr_pct": 36.1}, 422),
    ({"tenure_days": 29}, 422),
    ({"surprise": 1}, 422),
])
def test_simulate_validation(consented, body, code):
    r = consented.post("/api/flex-edi/simulate", json={"merchant_id": "kirana_ramesh", **body})
    assert r.status_code == code, r.text


def test_cap_below_floor_message(consented):
    r = consented.post("/api/flex-edi/simulate", json={"merchant_id": "kirana_ramesh", "floor": 1000, "cap": 500})
    assert "cap" in r.text and "floor" in r.text


# ================= round 3: fair stress metric, honest cost split, scenarios, risk, collections =================
from datetime import date, timedelta  # noqa: E402

import pandas as pd  # noqa: E402

import collections_engine as ce  # noqa: E402

RISK = {"X-Role": "RISK_OFFICER"}


def test_stress_metric_can_fail_for_flex():
    # sales just above the need: a 15% deduction pushes the day under it, for Flex as for Fixed
    hist = [1000.0, 1100.0] * 45
    sim = fx.simulate(hist, 20000, 24, flex_pct=15)
    assert sim["summary"]["flex_stress_days"] > 0


def test_cost_split_and_bank_buffer_sensitivity():
    sim = _sim("electronics_priya")
    cc = sim["cost_comparison"]
    assert cc["interest_difference_inr"] == pytest.approx(cc["flex"]["interest"] - cc["fixed"]["interest"], abs=0.01)
    assert cc["bounce_charges_avoided_inr"] == cc["fixed"]["expected_bounce_charges"]
    sb = cc["sensitivity_bank_buffer"]
    assert sb["buffer_inr"] == sim["fixed_edi"] and sb["fixed_bounces"] <= cc["fixed"]["expected_bounces"]
    assert "no bank buffer" in cc["headline"]
    # fixed interest runs for the fixed replay's actual days
    assert cc["fixed"]["interest"] == pytest.approx(
        fx.total_repayable(cc["fixed"]["principal"], sim["inputs"]["apr_pct"], cc["fixed"]["days_to_repay"]) - cc["fixed"]["principal"], abs=0.01)


def test_max_pct_copy_suggests_smaller_amount():
    sim = fx.simulate([0.0] * 90, 50000, 24, flex_pct=15)
    assert "smaller loan amount" in sim["tenure"]["note"] and "higher %" not in sim["tenure"]["note"]


def test_calibration_haircut_guard_and_thin_history():
    sim = _sim("kirana_ramesh")
    cal = sim["calibration"]
    assert cal["haircut"] == 0.8 and not cal["stressed_hits_max"]
    thin = fx.calibrate([3000.0] * 40, 20000, 24)
    assert thin["thin_history"] and thin["haircut"] == 0.7


@pytest.mark.parametrize("mid", ("kirana_ramesh", "electronics_priya"))
def test_out_of_sample_and_expected_loss_present(mid):
    r = _sim(mid)["risk"]
    o = r["out_of_sample"]
    assert o["train_days"] == "1-60" and o["error_days"] == o["realised_days"] - o["predicted_days"]
    el = r["expected_loss"]
    assert el["expected_loss_inr"] == pytest.approx(el["p_residual_at_max"] * el["mean_residual_inr"] * 0.65, abs=0.05)


def test_expected_loss_on_dead_history_is_large():
    el = fx.expected_loss([0.0] * 90, 50000, 24, 10, fx.total_repayable(50000, 24, 180))
    assert el["p_residual_at_max"] == 1.0 and el["expected_loss_inr"] > 0.6 * 50000


def test_kfs_scenarios_clause_and_schedule(consented):
    k = consented.get("/api/kfs/electronics_priya/aditya_birla").json()
    sc = k["loan"]["scenarios"]
    assert [s["scenario"].split(" ")[0] for s in sc] == ["slow", "expected", "worst"]
    assert sc[0]["days"] >= sc[1]["days"] and sc[2]["days"] == 210 and sc[2]["total_inr"] >= sc[0]["total_inr"]
    assert sc[1]["total_inr"] == k["loan"]["total_amount_payable_inr"]
    rep = k["repayment"]
    assert "carry trigger" in rep["carry_forward_clause"] and "carry_trigger_inr" in rep and "daily_floor_inr" not in rep
    assert "UPI-Autopay" in rep["backup_mandate"]
    weeks = k["repayment_schedule_annex"]["weeks"]
    assert weeks[-1]["balance_after_inr"] == 0
    assert sum(w["expected_deduction_inr"] for w in weeks) == pytest.approx(k["loan"]["total_amount_payable_inr"], abs=0.05)


# ---------------- data hygiene ----------------
def test_persona_cleaned_series_equals_raw_settlements():
    assert main._settlements("electronics_priya") == pytest.approx(_hist("electronics_priya"))


def _df(rows):
    df = pd.DataFrame(rows, columns=["txn_id", "ts", "payer", "payee", "amount", "kind"])
    df["ts"] = pd.to_datetime(df["ts"])
    return df


def test_hygiene_dedupe_refund_netting_and_outage():
    me = "m@upi"
    d0 = date(2026, 1, 5)
    days = [d0 + timedelta(days=i) for i in range(4)]
    df = _df([
        ("u1", "2026-01-05 10:00", "c1", me, 1000, "inflow"),
        ("u1", "2026-01-05 10:00", "c1", me, 1000, "inflow"),      # duplicate UTR
        ("u2", "2026-01-06 10:00", "c2", me, 500, "inflow"),
        ("r1", "2026-01-06 12:00", me, "c2", 800, "refund"),       # refund larger than the day's sales
        ("u3", "2026-01-07 10:00", "c3", me, 900, "inflow"),
        ("u4", "2026-01-08 10:00", "c4", me, 700, "inflow"),
    ])
    series, rep = ce.clean_daily(df, me, days, outage_dates=[days[3]])
    assert rep["duplicates_removed"] == 1 and rep["refunds_netted_inr"] == 800 and rep["outage_days_excluded"] == 1
    assert [a for _, a in series] == [1000, 0, 600]  # -300 carried into the next day; outage day dropped


def test_t1_batches_roll_over_sunday():
    sat = date(2026, 1, 10)  # a Saturday
    b = ce.t1_batches([(sat, 100.0), (sat + timedelta(days=1), 200.0), (sat + timedelta(days=2), 50.0)])
    assert b[0]["batch_date"] == date(2026, 1, 12) and b[0]["net_inr"] == 300.0  # Sat + Sun sales paid Monday
    assert b[1]["batch_date"] == date(2026, 1, 13)


def test_backup_mandate_trigger_after_zero_batches():
    d0 = date(2026, 1, 5)
    batches = [{"batch_date": d0 + timedelta(days=i), "sales_dates": [], "net_inr": 0.0 if i >= 3 else 2000.0}
               for i in range(12)]
    r = ce.run_collections("m", batches, 10000, 10)
    ev = [e for e in r["events"] if e["type"] == "BACKUP_MANDATE_TRIGGER"]
    assert len(ev) == 1 and ev[0]["batch_date"] == (d0 + timedelta(days=9)).isoformat()


def test_sales_diversion_alert():
    d0 = date(2026, 1, 1)
    daily = [(d0 + timedelta(days=i), 5000.0 if i < 50 else 1000.0) for i in range(60)]
    active = {d for d, _ in daily}
    alerts = ce.diversion_alerts(daily, active)
    assert alerts and alerts[0]["drop_pct"] >= 50
    assert ce.diversion_alerts(daily, set()) == []                    # device silent too: an outage, not diversion
    assert ce.diversion_alerts([(d, 5000.0) for d, _ in daily], active) == []


def test_collections_endpoint_idempotent_and_rbac(consented):
    body = {"merchant_id": "electronics_priya"}
    assert consented.post("/api/flex-edi/collections/run", json=body).status_code == 403
    import database
    database.reset_collections("electronics_priya")
    r1 = consented.post("/api/flex-edi/collections/run", json=body, headers=RISK).json()
    r2 = consented.post("/api/flex-edi/collections/run", json=body, headers=RISK).json()
    assert r1["ledger"]["inserted"] == r1["batches"] > 0
    assert r2["ledger"] == {"inserted": 0, "duplicates_ignored": r1["batches"]}
    assert len({x["collection_id"] for x in r1["rows"]}) == r1["batches"]
    assert all(x["deduction_inr"] <= x["net_settlement_inr"] for x in r1["rows"])
