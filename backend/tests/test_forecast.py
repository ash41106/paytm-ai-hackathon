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


def _fc(days=6, gap=6800.0):
    return {"crunch_detected": True, "crunch_gap_inr": gap, "crunch_in_days": days,
            "crunch_start": (date(2026, 12, 18) + timedelta(days=days - 1)).isoformat()}


def test_offer_right_sized_and_worded():
    p = fe.offer_plan(_fc(), 60000, 10, 4000, False, True, None, 12, today=date(2026, 12, 18))
    assert p["show_offer"] and p["offer"]["amount_inr"] == 7000
    assert p["offer"]["expected_repay_days"] == int(np.ceil(7000 / 400))
    assert "working-capital loan" in p["offer"]["product"] and "credit line" not in p["offer"]["headline"]
    d = p["delivery"]
    assert d["scheduled_at"] == "2026-12-21T10:00:00+05:30" and "soundbox_voice_hi" in d["channels"] and "रुपये" in d["soundbox_voice_hi"]
    assert fe.offer_plan(_fc(gap=900000), 60000, 10, 4000, False, True, None, 12)["offer"]["amount_inr"] == 60000


@pytest.mark.parametrize("kw,reason", [
    ({"has_active_sanction": True}, "ACTIVE_LOAN"),
    ({"fc": _fc(days=2)}, "TOO_SOON_TO_FUND"),
    ({"limit": 0}, "NOT_ELIGIBLE"),
    ({"last_nudge_at": "2026-12-15"}, "FREQUENCY_CAP"),
])
def test_suppression_rules(kw, reason):
    args = {"fc": _fc(), "limit": 60000, "flex_pct": 10, "avg_daily_sales": 4000, "has_active_sanction": False,
            "nudge_consent": True, "last_nudge_at": None, "now_ist_hour": 12, "today": date(2026, 12, 18)}
    args.update(kw)
    p = fe.offer_plan(**args)
    assert reason in p["suppressed_reasons"]
    if reason != "FREQUENCY_CAP":
        assert not p["show_offer"]
    else:
        assert p["delivery"]["channels"] == []


def test_no_nudge_consent_means_in_app_only_and_quiet_hours():
    p = fe.offer_plan(_fc(), 60000, 10, 4000, False, False, None, 22, today=date(2026, 12, 18))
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
    # a very small, fast-repaid ticket would breach the all-in cap with a fixed fee: refused, not hidden
    assert consented.get("/api/kfs/kirana_ramesh/hero_fincorp?amount=7000").status_code == 409
    assert consented.get("/api/kfs/kirana_ramesh/hero_fincorp?amount=7500").status_code == 422
    assert consented.get("/api/kfs/kirana_ramesh/hero_fincorp?amount=900000").status_code == 422


def test_priya_offer_kfs_matches_offer(consented):
    database.cancel_sanctions("electronics_priya")
    a = consented.get("/api/merchant/electronics_priya/analyze").json()
    po = a["proactive_offer"]
    assert po["show_offer"] and po["offer"]["amount_inr"] <= a["approved_limit"], (a["decision"], po)
    # default = the expected gap; the slow-sales gap is the upper option, and both stay within the limit
    fc = a["forecast"]
    assert po["offer"]["amount_inr"] < po["offer"]["upper_amount_inr"] <= a["approved_limit"]
    assert po["offer"]["amount_inr"] >= fc["gap_point_inr"] and po["offer"]["upper_amount_inr"] >= min(fc["gap_p20_inr"], a["approved_limit"])
    k = consented.get(f"/api/kfs/electronics_priya/{a['priced_lender_id']}?amount={po['offer']['amount_inr']}").json()
    assert k["loan"]["principal_inr"] == po["offer"]["amount_inr"] and k["loan"]["annual_percentage_rate_pct"] <= 36



def test_bridge_option_and_opening_cash_override(consented):
    p = fe.offer_plan({**_fc(), "crunch_end": "2026-12-25", "gap_point_inr": 4200.0}, 60000, 10, 4000, False, True, None, 12,
                      today=date(2026, 12, 18), apr_pct=24.0)
    b = p["offer"]["bridge"]
    assert b["repay_by"] == "2027-01-01" and b["days"] == 14 and "free" in b["text"]
    assert b["interest_if_repaid_then_inr"] == round(p["offer"]["amount_inr"] * 0.24 * 14 / 365, 2)
    assert p["offer"]["amount_inr"] == 5000 and p["offer"]["upper_amount_inr"] == 7000  # MIN_OFFER floor, P20 option
    base = consented.get("/api/merchant/electronics_priya/forecast").json()
    assert base["forecast"]["cash_model"]["opening_cash_source"] == "proxy_net_upi_7d"
    rich = consented.get("/api/merchant/electronics_priya/forecast?opening_cash=200000").json()
    assert rich["forecast"]["cash_model"]["opening_cash_inr"] == 200000 and not rich["forecast"]["crunch_detected"]
    assert not rich["proactive_offer"]["show_offer"] and "NO_CRUNCH" in rich["proactive_offer"]["suppressed_reasons"]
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
