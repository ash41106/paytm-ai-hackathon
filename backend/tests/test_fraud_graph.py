"""F4 fraud graph: false positives, adversarial variants, ego-net correctness, performance, endpoint gates."""
import time
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

import fraud_graph as fg
import main
from data_generator import PERSONAS, get_transactions

RISK = {"X-Role": "RISK_OFFICER"}


def _base(pid):
    return get_transactions(pid).copy(), PERSONAS[pid]["upi"]


def _add(df, rows):
    extra = pd.DataFrame(rows, columns=["ts", "payer", "payee", "amount", "kind"])
    extra["ts"] = pd.to_datetime(extra["ts"])
    return pd.concat([df, extra], ignore_index=True).sort_values("ts").reset_index(drop=True)


def test_personas_keep_their_decisions():
    assert fg.analyze_fraud("kirana_ramesh")["decision"] == "CLEAR"
    assert fg.analyze_fraud("electronics_priya")["decision"] == "CLEAR"
    v = fg.analyze_fraud("fraud_vikram")
    assert v["decision"] == "BLOCK" and v["is_fraud_flagged"] and sum(v["signals"].values()) >= 2
    assert main._underwrite("fraud_vikram")["decision"] == "REJECTED_FRAUD"
    assert v["model_version"] == fg.CONFIG["version"] and v["reason_codes"]


def test_refunds_are_not_loops():
    df, me = _base("kirana_ramesh")
    payers = df[df["payee"] == me].drop_duplicates("payer").head(30)
    rows = [(t + timedelta(hours=2), me, p, 250.0, "refund") for t, p in zip(payers["ts"], payers["payer"])]
    r = fg.analyze_transactions(_add(df, rows), me)
    assert r["cycle_count"] == 0 and r["reciprocity_ratio"] == 0 and r["decision"] == "CLEAR"
    assert r["refunds_excluded_inr"] == 30 * 250


def test_trade_partner_is_not_blocked():
    df, me = _base("kirana_ramesh")
    t0 = df["ts"].min()
    p = "wholesale.partner@paytm"
    rows = []
    for k in range(20):
        rows.append((t0 + timedelta(days=4 * k), p, me, 5000.0, "inflow"))
        rows.append((t0 + timedelta(days=4 * k + 1), me, p, 6000.0, "outflow"))
    r = fg.analyze_transactions(_add(df, rows), me)
    assert r["decision"] != "BLOCK" and not r["is_fraud_flagged"]


def test_jittered_ring_still_blocked():
    df, me = _base("fraud_vikram")
    df["amount"] = df["amount"] + 7
    r = fg.analyze_transactions(df, me)
    assert r["round_amount_ratio"] < 0.05 and r["decision"] == "BLOCK"


def test_slow_return_is_not_a_loop():
    me, c = "m@paytm", "c@paytm"
    t0 = pd.Timestamp("2026-01-01")
    rows = [(t0, c, me, 10000.0, "inflow"), (t0 + timedelta(days=60), me, c, 10000.0, "outflow")]
    rows += [(t0 + timedelta(days=i), f"s{i}@paytm", me, 500.0, "inflow") for i in range(50)]
    r = fg.analyze_transactions(_add(pd.DataFrame(columns=["ts", "payer", "payee", "amount", "kind"]), rows), me)
    assert r["cycle_count"] == 0 and r["reciprocity_ratio"] == 0


def test_only_loops_through_merchant_and_unique():
    me = "m@paytm"
    t0 = pd.Timestamp("2026-01-01")
    rows = []
    for k in range(3):  # merchant loop m -> a -> b -> m, time ordered
        t = t0 + timedelta(days=5 * k)
        rows += [(t, me, "a@paytm", 1000.0, "outflow"), (t + timedelta(hours=1), "a@paytm", "b@paytm", 1000.0, "p2p"),
                 (t + timedelta(hours=2), "b@paytm", me, 1000.0, "inflow")]
    # a loop among third parties only: x -> y -> z -> x (y is also a customer of the merchant)
    rows += [(t0, "x@paytm", "y@paytm", 900.0, "p2p"), (t0 + timedelta(hours=1), "y@paytm", "z@paytm", 900.0, "p2p"),
             (t0 + timedelta(hours=2), "z@paytm", "x@paytm", 900.0, "p2p"), (t0, "y@paytm", me, 300.0, "inflow")]
    df = _add(pd.DataFrame(columns=["ts", "payer", "payee", "amount", "kind"]), rows)
    r = fg.analyze_transactions(df, me)
    assert r["cycle_count"] == 1 and r["loop_proof"][0].count("→") == 3
    roles = {n["label"]: n["role"] for n in r["graph"]["nodes"]}
    assert all(v != "loop_counterparty" for k, v in roles.items() if k.startswith(("x", "z")))
    assert r["loop_volume_inr"] == 3000.0  # thinnest leg of the loop, not sum/2


def test_off_us_third_party_legs_ignored_by_default():
    df, me = _base("fraud_vikram")
    on = fg.analyze_transactions(df, me)
    allr = fg.analyze_transactions(df, me, on_us_only=False)
    assert "on-us" in on["data_scope"] and allr["cycle_count"] >= on["cycle_count"]


def test_performance_budget_50k_txns():
    rng = np.random.default_rng(1)
    me = "m@paytm"
    n = 50_000
    handles = np.array([f"h{i}@paytm" for i in range(5000)])
    payer = rng.choice(handles, n)
    payee = rng.choice(handles, n)
    to_me = rng.random(n) < 0.3
    payee = np.where(to_me, me, payee)
    ts = pd.Timestamp("2026-01-01") + pd.to_timedelta(rng.integers(0, 90 * 24 * 60, n), unit="m")
    df = pd.DataFrame({"ts": ts, "payer": payer, "payee": payee, "amount": rng.integers(100, 5000, n).astype(float),
                       "kind": "inflow"})
    t = time.perf_counter()
    r = fg.analyze_transactions(df, me)
    assert time.perf_counter() - t < 2.0
    assert r["compute"]["ego_nodes"] <= fg.CONFIG["max_ego_nodes"] + 1


def test_round_amount_is_integer_exact():
    m = fg._round_mask(pd.Series([5000.0, 1000.0000001, 999.99, 500.0, 2000.5]))
    assert m.tolist() == [True, True, False, False, False]


def test_cache_invalidates_on_new_data():
    a = fg._cached("kirana_ramesh", 1, "x")
    b = fg._cached("kirana_ramesh", 2, "x")
    assert a is not b


def test_endpoint_gates(consented, client):
    assert consented.get("/api/risk/fraud-graph?merchant_id=fraud_vikram").status_code == 403  # MERCHANT
    assert consented.get("/api/risk/fraud-graph?merchant_id=nobody", headers=RISK).status_code == 422
    r = consented.get("/api/risk/fraud-graph?merchant_id=fraud_vikram", headers=RISK)
    assert r.status_code == 200 and r.json()["decision"] == "BLOCK"
    assert all("@" not in n["id"] for n in r.json()["graph"]["nodes"])
    client.post("/api/consent/toggle", json={"subject_id": "fraud_vikram", "action": "revoke"})
    assert client.get("/api/risk/fraud-graph?merchant_id=fraud_vikram", headers=RISK).status_code == 403
    client.post("/api/consent/toggle", json={"subject_id": "fraud_vikram", "action": "grant"})


def test_salt_fails_closed_in_production(monkeypatch):
    import security
    monkeypatch.delenv("PULSE_TOKEN_SALT", raising=False)
    monkeypatch.setenv("PULSE_ENV", "production")
    with pytest.raises(RuntimeError):
        security._token_salt()



# ---------------- round 2 ----------------
def _ring(delay_days, me="m@paytm", n=40):
    t0 = pd.Timestamp("2026-01-01")
    rows = []
    for k in range(n):
        c = f"c{k % 5}@paytm"
        t = t0 + timedelta(days=2 * k)
        rows += [(t, c, me, 10000.0 + k, "inflow"), (t + timedelta(days=delay_days), me, c, 10000.0 + k, "outflow")]
    rows += [(t0 + timedelta(days=i % 90, hours=i % 12), f"s{i % 150}@paytm", me, 300.0 + i % 900, "inflow") for i in range(800)]
    return _add(pd.DataFrame(columns=["ts", "payer", "payee", "amount", "kind"]), rows), me


@pytest.mark.parametrize("delay", [4, 6, 10])
def test_delayed_ring_still_caught(delay):
    df, me = _ring(delay)
    r = fg.analyze_transactions(df, me)
    assert r["signals"]["reciprocity"] and r["decision"] in ("REFER", "BLOCK")
    assert r["reciprocity_by_window"]["30d"] > r["reciprocity_by_window"]["3d"]


def test_decoy_padding_keeps_two_way_counterparties(monkeypatch):
    df, me = _ring(0)
    t0 = pd.Timestamp("2026-01-01")
    rows = [(t0 + timedelta(hours=i), f"decoy{i}@paytm", me, 50000.0 + i, "inflow") for i in range(400)]
    df = _add(df, rows)
    monkeypatch.setitem(fg.CONFIG, "max_ego_nodes", 50)
    r = fg.analyze_transactions(df, me)
    labels = {n["label"] for n in r["graph"]["nodes"] if n["role"] == "loop_counterparty"}
    assert r["cycle_count"] >= 1 and labels


def test_truncated_search_forces_refer(monkeypatch):
    df, me = _base("kirana_ramesh")
    monkeypatch.setitem(fg.CONFIG, "time_budget_s", -1.0)
    me2 = "m@paytm"
    t0 = pd.Timestamp("2026-01-01")
    d = _add(pd.DataFrame(columns=["ts", "payer", "payee", "amount", "kind"]),
             [(t0, me2, "a@paytm", 100.0, "outflow"), (t0 + timedelta(hours=1), "a@paytm", me2, 100.0, "inflow")]
             + [(t0 + timedelta(days=i), f"s{i}@paytm", me2, 700.0, "inflow") for i in range(40)])
    r = fg.analyze_transactions(d, me2)
    assert r["compute"]["truncated"] and r["decision"] == "REFER"
    assert any(c["code"] == "FG05_INCOMPLETE" for c in r["reason_codes"])


def test_pt_handles_are_on_us_and_merchant_handles_merge():
    me, qr2 = "m@paytm", "m.qr2@ptyes"
    t0 = pd.Timestamp("2026-01-01")
    rows = []
    for k in range(5):  # loop m(qr2) -> a@ptaxis -> b@pthdfc -> m
        t = t0 + timedelta(days=5 * k)
        rows += [(t, qr2, "a@ptaxis", 1000.0, "outflow"), (t + timedelta(hours=1), "a@ptaxis", "b@pthdfc", 1000.0, "p2p"),
                 (t + timedelta(hours=2), "b@pthdfc", me, 1000.0, "inflow")]
    df = _add(pd.DataFrame(columns=["ts", "payer", "payee", "amount", "kind"]), rows)
    assert fg.analyze_transactions(df, me)["cycle_count"] == 0           # second QR not merged: loop invisible
    assert fg.analyze_transactions(df, me, my_handles=(qr2,))["cycle_count"] == 1


def test_b2b_concentration_alone_is_clear():
    me = "m@paytm"
    t0 = pd.Timestamp("2026-01-01")
    rows = [(t0 + timedelta(days=i), f"retailer{i % 4}@paytm", me, 7321.0 + i, "inflow") for i in range(80)]
    r = fg.analyze_transactions(_add(pd.DataFrame(columns=["ts", "payer", "payee", "amount", "kind"]), rows), me)
    assert r["signals"]["concentration"] and r["decision"] == "CLEAR"


def test_refer_holds_the_decision(consented, monkeypatch):
    import scorecard_ml
    real = fg.analyze_fraud("electronics_priya")
    refer = {**real, "decision": "REFER", "refer_for_review": True, "is_fraud_flagged": False,
             "evidence": ["test: referred"], "signals": {**real["signals"], "reciprocity": True}}
    uw = main.underwrite_profile(main.compute_features("electronics_priya"), refer)
    assert uw["decision"] == "PENDING_REVIEW" and uw["limit"] == 0 and uw["apr"] is None
    monkeypatch.setattr(main, "analyze_fraud", lambda mid: refer if mid == "electronics_priya" else real)
    a = consented.get("/api/merchant/electronics_priya/analyze").json()
    assert a["decision"] == "PENDING_REVIEW" and not any(o["eligible"] for o in a["offers"])
    assert all(o["ineligible_reason"] == "Under manual risk review" for o in a["offers"])
    assert consented.post("/api/kfs/accept", json={"merchant_id": "electronics_priya", "lender_id": "smfg_india",
                                                   "cooling_off_acknowledged": True}).status_code == 409
    logs = consented.get("/api/risk/audit-logs", headers=RISK).json()["logs"]
    assert any(l["event_type"] == "FRAUD_REFER" for l in logs)
    q = consented.get("/api/risk/review-queue", headers=RISK).json()["cases"]
    assert sum(1 for c in q if c["merchant_id"] == "electronics_priya" and c["status"] == "OPEN") == 1
    consented.get("/api/merchant/electronics_priya/analyze")
    q2 = consented.get("/api/risk/review-queue", headers=RISK).json()["cases"]
    assert len(q2) == len(q)  # idempotent queue
    assert consented.get("/api/risk/review-queue").status_code == 403
    assert scorecard_ml  # imported for the decide() path
