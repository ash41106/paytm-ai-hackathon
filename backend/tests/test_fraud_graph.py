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
    assert fg._is_round(5000.0) and fg._is_round(1000.0000001) and not fg._is_round(999.99) and not fg._is_round(500)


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
