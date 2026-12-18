"""F1 re-audit: model card + holdout AUC, PD calibration, bureau/KYC plug-ins, starter limit, feature hygiene."""
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

import bureau_stub
import main
from data_generator import END_DATE
from feature_engine import compute_features, features_from_inflow
from scorecard_ml import PD_CALIBRATION_MULT, get_scorecard, starter_limit

CLEAN = {"reciprocity_ratio": 0.0, "round_amount_ratio": 0.0, "payer_concentration_index": 0.1, "cycle_count": 0,
         "is_fraud_flagged": False, "evidence": []}
RISK = {"X-Role": "RISK_OFFICER"}


def test_model_card_holdout_and_synthetic_label(consented):
    sc = get_scorecard()
    assert 0.5 < sc.holdout_auc <= sc.train_auc
    card = consented.get("/api/risk/model-card", headers=RISK).json()
    assert "SYNTHETIC" in card["training_data"] and card["metrics"]["holdout_auc_20pct"] == sc.holdout_auc
    assert card["pd_calibration"]["multiplier"] == PD_CALIBRATION_MULT == main.EconomicsRequest().pd_multiplier
    assert card["monitoring_plan"] and card["limitations"]
    assert consented.get("/api/risk/model-card").status_code == 403
    r = sc.evaluate(compute_features("kirana_ramesh"), main.analyze_fraud("kirana_ramesh"))
    assert r["pd_calibrated"] == pytest.approx(min(0.99, r["probability_of_default"] * 2.5), abs=1e-4)
    assert "synthetic" in r["auc_label"]


def test_demo_decisions_unchanged_and_indicative_wording(consented):
    a = consented.get("/api/merchant/kirana_ramesh/analyze").json() if False else None  # avoid audit-dedupe interference
    for mid, dec, lim in (("kirana_ramesh", "AUTO_APPROVED", 60000), ("electronics_priya", "APPROVED_FLEX_EDI", 65000),
                          ("fraud_vikram", "REJECTED_FRAUD", 0)):
        uw = main._underwrite(mid)
        assert (uw["decision"], uw["limit"]) == (dec, lim)
        assert any("not available in demo" in x for x in uw["data_sources"])


def test_bureau_dpd_and_kyc_hits_decline():
    f = compute_features("kirana_ramesh")
    b = main.underwrite_profile(f, CLEAN, bureau=bureau_stub.bureau_pull("x", {"available": True, "dpd90_last_12m": True}))
    assert b["decision"] == "DECLINED_BUREAU" and b["limit"] == 0 and "90+" in b["rejection"]["summary"]
    k = main.underwrite_profile(f, CLEAN, kyc=bureau_stub.kyc_check("x", {"available": True, "pep": True}))
    assert k["decision"] == "DECLINED_KYC" and k["limit"] == 0


def _young_merchant(days_hist: int, per_day: float = 3000.0):
    rows = []
    for i in range(days_hist):
        d = pd.Timestamp(END_DATE - timedelta(days=days_hist - 1 - i))
        for j in range(4):
            rows.append((d + pd.Timedelta(hours=9 + j), f"c{(i + j) % 25}@upi", per_day / 4))
    inflow = pd.DataFrame(rows, columns=["ts", "payer", "amount"])
    daily = inflow.groupby(inflow["ts"].dt.normalize())["amount"].sum()
    idx = pd.date_range(END_DATE - timedelta(days=89), END_DATE)
    return inflow, daily.reindex(idx, fill_value=0.0)


def test_starter_limit_for_30_to_89_days_instead_of_decline():
    inflow, daily = _young_merchant(45)
    f = features_from_inflow(inflow, daily)
    assert f["history_days"] == 45 and f["monthly_gmv"] == pytest.approx(90000, rel=0.02)  # not diluted over 90 days
    uw = main.underwrite_profile(f, CLEAN)
    assert uw["decision"] == "APPROVED_STARTER" and uw["limit"] == starter_limit(f["monthly_gmv"]) == 9000
    assert uw["apr"] is not None and uw["apr"] <= 36
    inflow, daily = _young_merchant(20)
    assert main.underwrite_profile(features_from_inflow(inflow, daily), CLEAN)["decision"] == "DECLINED_THIN_FILE"
    assert starter_limit(1000) == 0 and starter_limit(10_000_000) == 15000


def test_feature_hygiene_nets_refunds(monkeypatch):
    import data_generator
    df = data_generator.get_transactions("kirana_ramesh").copy()
    me = data_generator.PERSONAS["kirana_ramesh"]["upi"]
    base = compute_features("kirana_ramesh")
    t = df["ts"].max()
    extra = pd.DataFrame([(t, me, "cust@upi", 9000.0, "refund")], columns=["ts", "payer", "payee", "amount", "kind"])
    df2 = pd.concat([df, extra], ignore_index=True)
    import feature_engine
    monkeypatch.setattr(feature_engine, "get_transactions", lambda pid: df2)
    f = compute_features.__wrapped__("kirana_ramesh")
    assert f["gmv_90d"] == pytest.approx(base["gmv_90d"] - 9000, abs=0.01)
