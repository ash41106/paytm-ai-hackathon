"""F1 merchant cash-flow underwriting: scorecard, policy, counterfactuals, edge cases and the analyze endpoint."""
import math

import numpy as np
import pandas as pd
import pytest

import main
from data_generator import DAYS, START_DATE
from feature_engine import compute_features, features_from_inflow
from fraud_graph import analyze_fraud
from scorecard_ml import (BASE_SCORE, CUTOFF, MIN_TIP_POINTS, POLICY, counterfactuals, get_scorecard,
                          limit_for, limit_multiplier)

PERSONAS = ("kirana_ramesh", "electronics_priya", "fraud_vikram")
CLEAN_FRAUD = {"reciprocity_ratio": 0.0, "round_amount_ratio": 0.0, "payer_concentration_index": 0.1,
               "is_fraud_flagged": False, "evidence": []}


def _uw(mid):
    return main._underwrite(mid)


# ---------------- explainability ----------------
@pytest.mark.parametrize("mid", PERSONAS)
def test_reason_points_sum_exactly_to_score(mid):
    sr = _uw(mid)["score"]
    assert sr["base_score"] == BASE_SCORE
    assert sr["base_score"] + sum(r["points"] for r in sr["reason_codes"]) == sr["score"]
    assert sr["base_score"] + sum(r["points"] for r in sr["merchant_reason_codes"]) == sr["score"]


def test_base_anchored_to_model_expected_value_no_constant_offset():
    for mid in PERSONAS:
        rows = {r["feature"]: r for r in _uw(mid)["score"]["reason_codes"]}
        assert "interaction_residual" not in rows
        assert abs(rows.get("calibration_offset", {"points": 0})["points"]) <= 2  # rounding only


def test_driver_ranking_ramesh_is_cash_flow_led():
    rows = [r for r in _uw("kirana_ramesh")["score"]["reason_codes"] if r["value"] is not None]
    top3 = [r["feature"] for r in rows[:3]]
    top5 = [r["feature"] for r in rows[:5]]
    assert "trading_hours_consistency" not in top5
    assert {"active_days_ratio", "cashflow_volatility_index", "repeat_sales_share"} <= set(top5)
    th = next(r for r in rows if r["feature"] == "trading_hours_consistency")
    assert abs(th["points"]) <= 10 and len(top3) == 3


def test_trading_hours_inside_training_range_and_weak():
    from scorecard_ml import _synthetic
    X, _ = _synthetic()
    col = X[:, 4]
    v = compute_features("kirana_ramesh")["trading_hours_consistency"]
    assert np.percentile(col, 5) < v < np.percentile(col, 99)
    sc = get_scorecard()
    from scorecard_ml import to_vector
    base = to_vector(compute_features("kirana_ramesh"), analyze_fraud("kirana_ramesh"))
    lo, hi = base.copy(), base.copy()
    lo[4], hi[4] = 0.8, 1.0
    assert sc.score_vector(hi) - sc.score_vector(lo) <= 15


def test_clipping_is_its_own_row(monkeypatch):
    import scorecard_ml
    monkeypatch.setattr(scorecard_ml, "BASE_SCORE", 100)  # force the unclipped score below the 300 floor
    sr = get_scorecard().evaluate(compute_features("fraud_vikram"), analyze_fraud("fraud_vikram"))
    assert sr["score"] == 300
    clip = [r for r in sr["reason_codes"] if r["feature"] == "score_clip"]
    assert len(clip) == 1 and clip[0]["points"] > 0 and "floor" in clip[0]["label"].lower()
    assert sr["base_score"] + sum(r["points"] for r in sr["reason_codes"]) == 300


# ---------------- demo numbers (HANDOVER section 4) ----------------
def test_demo_ramesh():
    uw = _uw("kirana_ramesh")
    assert uw["score"]["score"] == 755
    assert uw["decision"] == "AUTO_APPROVED" and uw["limit"] == 60000


def test_demo_priya():
    uw = _uw("electronics_priya")
    assert 660 <= uw["score"]["score"] <= 700
    assert uw["decision"] == "APPROVED_FLEX_EDI" and uw["limit"] == 65000


def test_demo_vikram():
    uw = _uw("fraud_vikram")
    assert uw["decision"] == "REJECTED_FRAUD" and uw["limit"] == 0 and uw["apr"] is None


# ---------------- repeat-customer metric ----------------
def test_repeat_metrics_are_distinct_and_labelled():
    f = compute_features("kirana_ramesh")
    assert f["repeat_sales_share"] == pytest.approx(0.73, abs=0.01)
    assert f["repeat_customer_share"] == pytest.approx(0.196, abs=0.01)
    row = next(r for r in _uw("kirana_ramesh")["score"]["reason_codes"] if r["feature"] == "repeat_sales_share")
    assert "73% of sales from repeat customers" in row["label"] and "20% of customers" in row["label"]


def test_trading_hours_consistency_is_day_to_day_metric():
    f = compute_features("kirana_ramesh")
    assert "peak_hour_consistency" not in f
    assert 0.0 <= f["trading_hours_consistency"] <= 1.0


# ---------------- limit policy ----------------
def test_limit_monotonic_in_score_and_gmv():
    gmvs = [0, 5000, 20000, 50000, 165682, 280000, 1_000_000, 5_000_000]
    for g in gmvs:
        lims = [limit_for(s, g, False) for s in range(300, 901)]
        assert all(b >= a for a, b in zip(lims, lims[1:]))
    for s in range(600, 901, 10):
        lims = [limit_for(s, g, False) for g in gmvs]
        assert all(b >= a for a, b in zip(lims, lims[1:]))


def test_limit_never_exceeds_policy_share_and_rounds_down():
    for s in range(600, 901, 7):
        for g in np.linspace(1000, 2_000_000, 300):
            lim = limit_for(s, g, False)
            assert lim <= g * limit_multiplier(s) + 1e-6
            assert lim % POLICY.limit_step == 0
            assert lim == 0 or lim >= POLICY.min_loan
    assert limit_for(800, 10000, False) == 0  # 38% of 10k < min loan: no round-up to 5k
    assert limit_for(599, 1e6, False) == 0 and limit_for(800, 1e6, True) == 0
    assert limit_for(900, 1e9, False) == POLICY.max_limit


# ---------------- counterfactuals ----------------
@pytest.mark.parametrize("mid", ["kirana_ramesh", "electronics_priya"])
def test_counterfactuals_valid(mid):
    uw = _uw(mid)
    tips = counterfactuals(get_scorecard(), uw["features"], uw["fraud"], uw["score"]["score"], uw["limit"], uw["decision"])
    for t in tips:
        assert t["score_delta"] > 0 and t["new_score"] == uw["score"]["score"] + t["score_delta"] <= 900
        assert t["score_delta"] >= MIN_TIP_POINTS or t["limit_delta_inr"] > 0
        assert t["horizon_days"] in (30, 90)
        assert "peak" not in t["action"].lower() and "concentrate" not in t["action"].lower()
        assert t["feature"] not in ("reciprocity_ratio", "round_amount_ratio")


def test_counterfactual_targets_realistic():
    uw = _uw("kirana_ramesh")
    tips = counterfactuals(get_scorecard(), uw["features"], uw["fraud"], uw["score"]["score"], uw["limit"], uw["decision"])
    for t in tips:
        if t["feature"] == "repeat_sales_share":
            assert "73% to 83%" in t["action"] and "90 days" in t["action"]
        if t["feature"] == "active_days_ratio":
            assert "30 days" in t["action"] and "100%" not in t["action"]


def test_no_tips_for_fraud_flagged():
    uw = _uw("fraud_vikram")
    assert counterfactuals(get_scorecard(), uw["features"], uw["fraud"], uw["score"]["score"], 0, uw["decision"]) == []
    assert "90 days of organic" in uw["rejection"]["appeal"]
    assert "₹" not in uw["rejection"]["appeal"]


def test_declined_score_tips_reach_cutoff_or_are_multi_step():
    feats = _profile(repeat=0.2, active=0.7, vol=1.4, cv=1.4, hours=0.45, gmv=60000)
    fraud = {**CLEAN_FRAUD, "payer_concentration_index": 0.4}
    uw = main.underwrite_profile(feats, fraud)
    score = uw["score"]["score"]
    assert uw["decision"] == "DECLINED_SCORE"
    tips = counterfactuals(get_scorecard(), feats, fraud, score, 0, uw["decision"])
    assert tips
    for t in tips:
        assert t["apr_delta_pct"] == 0.0
        assert t["reaches_cutoff"] or t["multi_step"]
        if not t["multi_step"]:
            assert t["new_score"] >= CUTOFF


# ---------------- edge cases ----------------
def _profile(repeat, active, vol, cv, hours, gmv, txns=1500):
    return {"monthly_gmv": gmv, "gmv_90d": gmv * 3, "txn_count_90d": txns, "unique_payers": 300,
            "active_days": int(active * 90), "active_days_ratio": active, "repeat_sales_share": repeat,
            "repeat_customer_share": repeat / 3, "avg_ticket_size": 300.0, "ticket_cv": cv,
            "trading_hours_consistency": hours, "cashflow_volatility_index": vol}


def _daily(values):
    idx = [START_DATE + pd.Timedelta(days=i) for i in range(DAYS)]
    return pd.Series(values, index=idx, dtype=float)


def _assert_finite(f):
    for k, v in f.items():
        assert math.isfinite(v), k


def test_zero_gmv_no_crash_and_thin_file():
    inflow = pd.DataFrame({"ts": pd.Series(dtype="datetime64[ns]"), "payer": pd.Series(dtype=str), "amount": pd.Series(dtype=float)})
    f = features_from_inflow(inflow, _daily(np.zeros(DAYS)))
    _assert_finite(f)
    uw = main.underwrite_profile(f, CLEAN_FRAUD)
    assert uw["decision"] == "DECLINED_THIN_FILE" and uw["limit"] == 0 and uw["apr"] is None
    assert "cut-off" not in uw["rejection"]["summary"]


def test_single_transaction_no_nan():
    ts = pd.Timestamp(START_DATE) + pd.Timedelta(hours=10)
    inflow = pd.DataFrame({"ts": [ts], "payer": ["a@upi"], "amount": [500.0]})
    vals = np.zeros(DAYS); vals[0] = 500
    f = features_from_inflow(inflow, _daily(vals))
    _assert_finite(f)
    assert main.underwrite_profile(f, CLEAN_FRAUD)["decision"] == "DECLINED_THIN_FILE"


def test_all_new_customers():
    rng = np.random.default_rng(1)
    n = 900
    ts = pd.Timestamp(START_DATE) + pd.to_timedelta(rng.integers(0, DAYS * 24, n), unit="h")
    inflow = pd.DataFrame({"ts": ts, "payer": [f"p{i}@upi" for i in range(n)], "amount": rng.uniform(100, 600, n)})
    daily = inflow.groupby(inflow["ts"].dt.date)["amount"].sum()
    daily = daily.reindex([START_DATE + pd.Timedelta(days=i) for i in range(DAYS)], fill_value=0.0)
    f = features_from_inflow(inflow, daily)
    _assert_finite(f)
    assert f["repeat_sales_share"] == 0 and f["repeat_customer_share"] == 0
    uw = main.underwrite_profile(f, CLEAN_FRAUD)
    assert uw["score"]["base_score"] + sum(r["points"] for r in uw["score"]["reason_codes"]) == uw["score"]["score"]


def test_nan_inputs_never_reach_model_or_approve():
    f = _profile(repeat=float("nan"), active=0.9, vol=float("inf"), cv=float("nan"), hours=0.8, gmv=float("nan"))
    uw = main.underwrite_profile(f, CLEAN_FRAUD)
    assert 300 <= uw["score"]["score"] <= 900
    assert uw["decision"] == "DECLINED_THIN_FILE" and uw["limit"] == 0


def test_low_gmv_gives_honest_decline():
    f = _profile(repeat=0.7, active=0.98, vol=0.2, cv=0.3, hours=0.9, gmv=20000)
    uw = main.underwrite_profile(f, CLEAN_FRAUD)
    assert uw["score"]["score"] >= CUTOFF
    assert uw["decision"] == "DECLINED_LOW_GMV" and uw["limit"] == 0 and uw["apr"] is None
    assert f"score {uw['score']['score']} clears" in uw["rejection"]["summary"]


# ---------------- API ----------------
def test_analyze_requires_consent(client):
    client.post("/api/consent/toggle", json={"subject_id": "kirana_ramesh", "action": "revoke"})
    r = client.get("/api/merchant/kirana_ramesh/analyze")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "DPDP_CONSENT_MISSING"


def test_analyze_unknown_id_422(consented):
    assert consented.get("/api/merchant/nobody/analyze").status_code == 422


def test_analyze_payload_and_audit_dedupe(consented):
    rows_before = consented.get("/api/risk/audit-logs", headers={"X-Role": "RISK_OFFICER"}).json()["chain"]["rows"]
    a = consented.get("/api/merchant/kirana_ramesh/analyze").json()
    b = consented.get("/api/merchant/kirana_ramesh/analyze").json()
    rows_after = consented.get("/api/risk/audit-logs", headers={"X-Role": "RISK_OFFICER"}).json()["chain"]
    assert rows_after["valid"] and rows_after["rows"] == rows_before + 1  # same decision same day: one row
    assert a["decision_id"] == b["decision_id"]
    assert a["approved_limit"] == 60000 and a["base_apr_pct"] is not None
    sc = a["scorecard"]
    assert sc["base_score"] + sum(r["points"] for r in sc["reason_codes"]) == sc["score"]
    v = consented.get("/api/merchant/fraud_vikram/analyze").json()
    assert v["decision"] == "REJECTED_FRAUD" and v["counterfactuals"] == [] and v["base_apr_pct"] is None


def test_low_gmv_tips_only_unlock_a_limit_and_no_apr():
    f = _profile(repeat=0.7, active=0.98, vol=0.2, cv=0.3, hours=0.9, gmv=28000)
    uw = main.underwrite_profile(f, CLEAN_FRAUD)
    assert uw["decision"] == "DECLINED_LOW_GMV"
    tips = counterfactuals(get_scorecard(), f, CLEAN_FRAUD, uw["score"]["score"], 0, uw["decision"])
    assert "monthly_gmv_lakh" in {t["feature"] for t in tips}
    for t in tips:
        assert t["limit_delta_inr"] > 0 and t["apr_delta_pct"] == 0.0 and "APR" not in t["text"]


def test_no_trivial_active_days_tip_for_daily_merchant():
    uw = _uw("kirana_ramesh")  # 88/90 days
    tips = counterfactuals(get_scorecard(), uw["features"], uw["fraud"], uw["score"]["score"], uw["limit"], uw["decision"])
    assert all(t["feature"] != "active_days_ratio" for t in tips)


def test_fraud_summary_matches_evidence():
    uw = _uw("fraud_vikram")
    s = uw["rejection"]["summary"]
    assert "in round amounts" not in s
    assert f"{uw['fraud']['round_amount_ratio'] * 100:.0f}% of collections are round-figure" in s
    assert f"{uw['fraud']['reciprocity_ratio'] * 100:.0f}%" in s


@pytest.mark.parametrize("signal", ["round_amount_ratio", "reciprocity_ratio"])
def test_small_integrity_shares_are_near_neutral(signal):
    f, fr = compute_features("kirana_ramesh"), analyze_fraud("kirana_ramesh")
    sc = get_scorecard()
    s0 = sc.evaluate(f, {**fr, signal: 0.0})["score"]
    s3 = sc.evaluate(f, {**fr, signal: 0.03})["score"]
    assert abs(s0 - s3) <= 8
    assert _uw("fraud_vikram")["decision"] == "REJECTED_FRAUD"


def test_merchant_view_merges_clean_pattern_after_cash_flow():
    sr = _uw("kirana_ramesh")["score"]
    rows = sr["merchant_reason_codes"]
    feats = [r["feature"] for r in rows]
    assert "clean_pattern" in feats
    assert not set(feats) & {"round_amount_ratio", "reciprocity_ratio", "payer_concentration_index"}
    i = feats.index("clean_pattern")
    assert all(r["value"] is not None for r in rows[:i])  # cash-flow drivers come first
    full = {r["feature"] for r in sr["reason_codes"]}
    assert {"round_amount_ratio", "reciprocity_ratio"} & full  # full detail kept for the Risk view / API


def test_merchant_view_keeps_negative_integrity_rows_separate():
    rows = _uw("fraud_vikram")["score"]["merchant_reason_codes"]
    assert any(r["feature"] == "reciprocity_ratio" and r["points"] < 0 for r in rows)


def test_audit_dedupe_is_daily_and_logs_changes():
    import database as db
    db.init_db()
    a = db.append_audit("UNDERWRITING_DECISION", "x***@upi", score=700, decision="AUTO_APPROVED")
    assert db.recent_decision("UNDERWRITING_DECISION", "x***@upi", 700, "AUTO_APPROVED") == a
    assert db.recent_decision("UNDERWRITING_DECISION", "x***@upi", 701, "AUTO_APPROVED") is None
    assert db.recent_decision("UNDERWRITING_DECISION", "x***@upi", 700, "DECLINED_SCORE") is None


def test_persona_label_is_neutral():
    from data_generator import PERSONAS as P
    assert "fraud" not in P["fraud_vikram"]["tagline"].lower()
