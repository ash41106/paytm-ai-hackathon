"""F6 forecast and proactive offer: cash-model crunch, backtest bands, cold start, festivals, suppression, nudges."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

import database
import forecast_engine as fe
import main

RISK = {"X-Role": "RISK_OFFICER"}
ME = "m@paytm"


def _series(values, end=date(2026, 12, 17)):
    idx = pd.to_datetime([end - timedelta(days=len(values) - 1 - i) for i in range(len(values))])
    return pd.Series(values, index=idx, dtype=float)


def _txns(s, restock=None, weekday=0):
    rows = [(d + pd.Timedelta(hours=12), f"c{i % 30}@paytm", ME, float(v), "inflow") for i, (d, v) in enumerate(s.items()) if v > 0]
    if restock:
        rows += [(d + pd.Timedelta(hours=15), ME, "supplier@hdfcbank", float(restock), "outflow")
                 for d in s.index if d.weekday() == weekday]
    df = pd.DataFrame(rows, columns=["ts", "payer", "payee", "amount", "kind"])
    df["ts"] = pd.to_datetime(df["ts"])
    return df


def _stable(n=90, level=5000.0, seed=1):
    rng = np.random.default_rng(seed)
    return _series(level * (1 + 0.08 * rng.standard_normal(n)))


def test_stable_series_has_no_crunch():
    s = _stable()
    f = fe.forecast_from(s, _txns(s, restock=8000), ME)  # restock well below weekly sales
    assert not f["crunch_detected"] and f["crunch_gap_inr"] == 0


def test_engineered_dip_with_committed_restock_is_a_crunch():
    s = _stable()
    s.iloc[-7:] = 600.0  # sales collapse in the last week (off-season)
    f = fe.forecast_from(s, _txns(s, restock=30000, weekday=(s.index[-1] + pd.Timedelta(days=5)).weekday()), ME)
    assert f["crunch_detected"] and f["crunch_gap_inr"] > 0
    assert any(c["cadence"] == "weekly" for c in f["committed_outflows"])
    path = f["cash_model"]["balance_path"]
    assert min(path) < 0 and f["crunch_in_days"] == next(i for i, b in enumerate(path) if b < 0) + 1


def test_band_coverage_and_backtest_metric():
    s = _stable(seed=3)
    bt = fe.backtest(s)
    assert bt["origins"] > 0 and bt["coverage_p10_p90_pct"] >= 70 and bt["wape_pct"] < 20
    f = fe.forecast_from(s, _txns(s), ME)
    assert all(x["lower"] <= x["p20"] <= x["forecast"] <= x["upper"] for x in f["forecast"])


def test_cold_start_no_forecast():
    s = _stable(n=20)
    f = fe.forecast_from(s, _txns(s), ME)
    assert f["cold_start"] and f["forecast"] == [] and not f["crunch_detected"] and "cohort prior" in f["message"]


def test_outage_days_are_missing_not_zero():
    s = _stable()
    out = frozenset(pd.to_datetime(s.index[-10:-7]).date)
    f = fe.forecast_from(s, _txns(s), ME, outage_dates=frozenset(pd.to_datetime(list(out))))
    assert len(f["history"]) == len(s) - 3


def test_festival_widens_bands():
    s = _stable()
    f = fe.forecast_from(s, _txns(s), ME)
    xmas = next(x for x in f["forecast"] if x["date"] == "2026-12-25")
    normal = next(x for x in f["forecast"] if not x["festival"])
    assert xmas["festival"] == "Christmas" and "Christmas" in f["festivals_in_horizon"]
    assert (xmas["upper"] - xmas["lower"]) / xmas["forecast"] > (normal["upper"] - normal["lower"]) / normal["forecast"]


def test_demo_personas():
    assert not fe.forecast_14d("kirana_ramesh")["crunch_detected"]
    p = fe.forecast_14d("electronics_priya")
    assert p["crunch_detected"] and p["crunch_in_days"] >= fe.MIN_LEAD_DAYS and p["committed_outflows"]


def _fc(days=6, gap=6800.0, point=None):
    return {"crunch_detected": True, "crunch_gap_inr": gap, "gap_point_inr": point if point is not None else gap,
            "crunch_in_days": days, "crunch_start": (date(2026, 12, 18) + timedelta(days=days - 1)).isoformat(),
            "crunch_end": (date(2026, 12, 18) + timedelta(days=days + 1)).isoformat()}


FIT = lambda amount: {"lender_id": "hero_fincorp", "lender_name": "Hero", "apr_pct": 24.0}  # noqa: E731


def _plan(**kw):
    args = {"fc": _fc(), "limit": 60000, "flex_pct": 10, "avg_daily_sales": 4000, "has_active_sanction": False,
            "nudge_consent": True, "last_nudge_at": None, "now_ist_hour": 12, "today": date(2026, 12, 18), "fit_fn": FIT}
    args.update(kw)
    return fe.offer_plan(**args)


def test_bridge_offer_right_sized_no_fee_and_worded():
    p = _plan(fc=_fc(gap=9100, point=4200))
    o = p["offer"]
    assert p["show_offer"] and o["product_code"] == "BRIDGE" and o["lender_id"] == "hero_fincorp"
    assert o["amount_inr"] == 5000 and o["upper_amount_inr"] == 10000          # ceil to ₹1k, no other floor
    assert o["processing_fee_inr"] == 0 and o["all_in_apr_pct"] == o["apr_pct"] == 24.0
    assert o["repay_by"] == "2027-01-01" and o["tenure_days"] == 14             # crunch end + 7 days
    assert o["interest_if_held_to_end_inr"] == round(5000 * 0.24 * 14 / 365, 2)
    assert "no fee" in o["headline"].lower() and "repay early free" in o["headline"].lower() and "credit line" not in o["headline"]
    d = p["delivery"]
    assert d["scheduled_at"] == "2026-12-21T10:00:00+05:30" and "soundbox_voice_hi" in d["channels"] and "रुपये" in d["soundbox_voice_hi"]
    assert _plan(fc=_fc(gap=900000, point=800000))["offer"]["amount_inr"] == 60000  # capped at the limit


def test_principal_never_inflated_for_pricing():
    seen = []
    p = _plan(fc=_fc(point=1200, gap=3000), fit_fn=lambda a: seen.append(a) or FIT(a))
    assert p["offer"]["amount_inr"] == 2000 and seen == [2000]   # priced once, at the expected need


def test_no_compliant_lender_withholds_offer():
    p = _plan(fit_fn=lambda a: None)
    assert not p["show_offer"] and p["offer"] is None and p["delivery"] is None
    assert "NO_COMPLIANT_PRICING" in p["suppressed_reasons"]


@pytest.mark.parametrize("kw,reason", [
    ({"has_active_sanction": True}, "ACTIVE_LOAN"),
    ({"fc": _fc(days=2)}, "TOO_SOON_TO_FUND"),
    ({"limit": 0}, "NOT_ELIGIBLE"),
    ({"last_nudge_at": "2026-12-15"}, "FREQUENCY_CAP"),
])
def test_suppression_rules(kw, reason):
    p = _plan(**kw)
    assert reason in p["suppressed_reasons"]
    if reason != "FREQUENCY_CAP":
        assert not p["show_offer"]
    else:
        assert p["show_offer"] and p["delivery"]["channels"] == []


def test_no_nudge_consent_means_in_app_only_and_quiet_hours():
    p = _plan(nudge_consent=False, now_ist_hour=22)
    assert p["show_offer"] and p["delivery"]["channels"] == ["in_app"] and p["delivery"]["soundbox_voice_hi"] is None
    assert p["delivery"]["quiet_hours_now"] and p["delivery"]["scheduled_at"].endswith("T10:00:00+05:30")


def test_endpoints_backtest_consent_and_schedule(consented):
    assert consented.get("/api/forecast/electronics_priya/backtest").status_code == 403
    bt = consented.get("/api/forecast/electronics_priya/backtest", headers=RISK).json()["backtest"]
    assert bt["origins"] > 0 and bt["wape_pct"] is not None
    consented.post("/api/consent/nudge", json={"subject_id": "electronics_priya", "action": "revoke"})
    assert consented.get("/api/consent/nudge/electronics_priya").json()["granted"] is False
    database.cancel_sanctions("electronics_priya")
    a = consented.get("/api/merchant/electronics_priya/analyze").json()
    po = a["proactive_offer"]
    if a["approved_limit"] > 0:
        assert po["offer"]["amount_inr"] <= a["approved_limit"]
        assert "NO_NUDGE_CONSENT_PUSH_AND_VOICE_SUPPRESSED" in po["suppressed_reasons"]
    consented.post("/api/consent/nudge", json={"subject_id": "electronics_priya", "action": "grant"})
    r1 = consented.post("/api/merchant/electronics_priya/nudge/schedule", headers=RISK).json()
    r2 = consented.post("/api/merchant/electronics_priya/nudge/schedule", headers=RISK).json()
    if r1["show_offer"]:
        assert r1["scheduled"] and not r2["scheduled"]  # idempotent per crunch window
    assert consented.post("/api/merchant/electronics_priya/nudge/schedule").status_code == 403


def test_kfs_prefilled_with_right_sized_amount(consented):
    k = consented.get("/api/kfs/kirana_ramesh/hero_fincorp?amount=30000").json()
    assert k["loan"]["principal_inr"] == 30000 and k["loan"]["processing_fee_inr"] == round(30000 * 0.015 * 1.18, 2)
    assert k["loan"]["annual_percentage_rate_pct"] <= 36
    assert consented.get("/api/kfs/kirana_ramesh/hero_fincorp?amount=7500").status_code == 422


def test_priya_bridge_offer_and_kfs(consented):
    database.cancel_sanctions("electronics_priya")
    a = consented.get("/api/merchant/electronics_priya/analyze").json()
    po, fc = a["proactive_offer"], a["forecast"]
    assert po["show_offer"], po
    o = po["offer"]
    assert o["lender_id"] and o["processing_fee_inr"] == 0
    assert o["amount_inr"] == min(a["approved_limit"], int(np.ceil(fc["gap_point_inr"] / 1000) * 1000))  # no upsizing
    assert o["amount_inr"] < o["upper_amount_inr"] <= a["approved_limit"]
    k = consented.get(f"/api/kfs/electronics_priya/{o['lender_id']}?product=bridge").json()
    loan = k["loan"]
    assert loan["principal_inr"] == o["amount_inr"] and loan["processing_fee_inr"] == 0
    assert loan["annual_percentage_rate_pct"] == o["all_in_apr_pct"] <= 36
    assert loan["expected_tenure_days"] == o["tenure_days"] and loan["total_interest_inr"] == o["interest_if_held_to_end_inr"]
    assert "free" in loan["tenure_note"] and k["product"]["code"] == "BRIDGE"
    up = consented.get(f"/api/kfs/electronics_priya/{o['lender_id']}?product=bridge&amount={o['upper_amount_inr']}").json()
    assert up["loan"]["principal_inr"] == o["upper_amount_inr"]
    assert consented.get(f"/api/kfs/electronics_priya/{o['lender_id']}?product=bridge&amount={o['upper_amount_inr'] + 1000}").status_code in (409, 422)
    other = next(x["lender_id"] for x in a["offers"] if x["eligible"] and x["lender_id"] != o["lender_id"])
    assert consented.get(f"/api/kfs/electronics_priya/{other}?product=bridge").status_code == 409
    r = consented.post("/api/kfs/accept", json={"merchant_id": "electronics_priya", "lender_id": o["lender_id"],
                                                "cooling_off_acknowledged": True, "kfs_sha256": k["kfs_sha256"],
                                                "product": "bridge"})
    assert r.status_code == 200 and r.json()["sanction_letter"]["principal_inr"] == o["amount_inr"]
    database.cancel_sanctions("electronics_priya")


def test_opening_cash_override_50k_and_200k(consented):
    database.cancel_sanctions("electronics_priya")
    base = consented.get("/api/merchant/electronics_priya/forecast").json()
    assert base["forecast"]["cash_model"]["opening_cash_source"] == "proxy_net_upi_7d"
    mid = consented.get("/api/merchant/electronics_priya/forecast?opening_cash=50000").json()
    po = mid["proactive_offer"]
    assert mid["forecast"]["cash_model"]["opening_cash_inr"] == 50000
    if po["offer"] is not None:
        assert po["offer"]["lender_id"] and po["show_offer"]          # never an offer without a lender
    else:
        assert not po["show_offer"]
    assert mid["forecast"]["gap_point_inr"] <= base["forecast"]["gap_point_inr"]
    rich = consented.get("/api/merchant/electronics_priya/forecast?opening_cash=200000").json()
    assert not rich["forecast"]["crunch_detected"] and not rich["proactive_offer"]["show_offer"]
    assert consented.get("/api/merchant/electronics_priya/forecast?opening_cash=-5").status_code == 422


def test_nudge_outcomes_and_precision(consented):
    rep0 = consented.get("/api/risk/nudges", headers=RISK).json()
    assert consented.get("/api/risk/nudges").status_code == 403
    assert consented.post("/api/risk/nudges/999999/outcome", json={"crunch_happened": True}, headers=RISK).status_code == 404
    if rep0["nudges"]:
        nid = rep0["nudges"][0]["id"]
        consented.post(f"/api/risk/nudges/{nid}/outcome", json={"crunch_happened": True}, headers=RISK)
        rep = consented.get("/api/risk/nudges", headers=RISK).json()
        assert rep["judged"] >= 1 and rep["crunch_precision"] is not None
        row = next(r for r in rep["nudges"] if r["id"] == nid)
        assert row["crunch_happened"] == 1


# ---------------- round 4 ----------------
def test_gap_and_offer_monotone_in_opening_cash():
    """Property: more opening cash never means a larger gap or a larger offer (0 … ₹2 lakh)."""
    import pandas as pd
    from data_generator import daily_settlements, get_transactions, PERSONAS
    for mid in ("electronics_priya", "kirana_ramesh"):
        d = daily_settlements(mid)
        s = pd.Series(d.values, index=pd.to_datetime(d.index))
        prev = None
        for cash in range(0, 200001, 5000):
            f = fe.forecast_from(s, get_transactions(mid), PERSONAS[mid]["upi"], opening_cash=cash)
            p = _plan(fc=f) if f["crunch_detected"] else None
            cur = (f["gap_point_inr"] if f["crunch_detected"] else 0.0, f["gap_p20_inr"] if f["crunch_detected"] else 0.0,
                   (p["offer"]["amount_inr"] if p and p["offer"] else 0), (p["offer"]["upper_amount_inr"] if p and p["offer"] else 0))
            if prev:
                assert all(c <= q + 1e-6 for c, q in zip(cur, prev)), (mid, cash, cur, prev)
            prev = cur


def test_headline_shows_honest_repayment(consented):
    database.cancel_sanctions("electronics_priya")
    o = consented.get("/api/merchant/electronics_priya/analyze").json()["proactive_offer"]["offer"]
    assert o["expected_repaid_in_window_inr"] is not None and o["expected_total_days_if_not_prepaid"] > o["tenure_days"]
    assert o["rolls_into_flex_inr"] == pytest.approx(o["amount_inr"] - o["expected_repaid_in_window_inr"], abs=0.01)
    assert "continues on Flex-EDI" in o["headline"] and f"{o['expected_total_days_if_not_prepaid']} days in total" in o["headline"]
    assert "waived by the lender" in o["fee_note"]


def test_bridge_frequency_limit():
    p = _plan(last_bridge_at="2026-11-01")
    assert not p["show_offer"] and "BRIDGE_FREQUENCY_LIMIT" in p["suppressed_reasons"]
    assert _plan(last_bridge_at="2026-09-01")["show_offer"]


def test_bridge_accept_blocks_next_bridge(consented):
    database.cancel_sanctions("electronics_priya")
    a = consented.get("/api/merchant/electronics_priya/analyze").json()
    o = a["proactive_offer"]["offer"]
    assert o, a["proactive_offer"]["suppressed_reasons"]
    k = consented.get(f"/api/kfs/electronics_priya/{o['lender_id']}?product=bridge").json()
    assert "waived by the lender" in k["loan"]["processing_fee_note"]
    consented.post("/api/kfs/accept", json={"merchant_id": "electronics_priya", "lender_id": o["lender_id"],
                                            "cooling_off_acknowledged": True, "kfs_sha256": k["kfs_sha256"], "product": "bridge"})
    assert database.last_bridge("electronics_priya")
    import main as m
    uw = m._underwrite("electronics_priya")
    plan = m._offer_plan("electronics_priya", uw, m._flex("electronics_priya", uw))
    assert "BRIDGE_FREQUENCY_LIMIT" in plan["suppressed_reasons"]
    database.cancel_sanctions("electronics_priya")
    assert database.last_bridge("electronics_priya") is None  # cancelled (cooling-off exit / demo reset) does not count


def test_demo_date_env_pins_today(monkeypatch):
    import data_generator as dg
    monkeypatch.setenv("PULSE_DEMO_DATE", "2026-12-18")
    assert dg.today() == date(2026, 12, 18)
    monkeypatch.delenv("PULSE_DEMO_DATE")
    assert dg.today() == date.today()
