"""Circular-trading / round-tripping detector on the merchant's UPI money-flow ego-network.

Production assumptions (stated, not hidden):
* Visibility: a PSP sees only legs that touch its own handles (on-us) plus the merchant's own legs. With
  `on_us_only=True` (default) third-party legs are kept only when BOTH handles are on-us (@paytm), so the detector never
  relies on PSP-to-PSP legs Paytm would not have. Off-us loops are a roadmap item (NPCI / bureau signals).
* Refunds, chargebacks and reversals are not trade: they are excluded and netted against the payer's inflow.
* A loop is money that comes BACK: legs must be time-ordered, each within WINDOW_DAYS of the previous one.
* Only loops through the merchant count (ego-net); third parties only on other people's loops are never labelled.
* Work is bounded: the ego-net is capped (MAX_EGO_NODES by volume), cycle enumeration has a count and time budget.
* Decision: CLEAR / REFER (manual review queue, with reason codes) / BLOCK (high score AND >= 2 independent signals).
"""
from __future__ import annotations

import time
from bisect import bisect_left
from collections import defaultdict, deque
from functools import lru_cache
from typing import Any

import networkx as nx
import pandas as pd

from data_generator import PERSONAS, get_transactions
from security import mask_upi, tokenize

CONFIG: dict[str, Any] = {
    "version": "fraud-graph-egonet-v2.0",
    "weights": {"reciprocity": 0.40, "round_amount": 0.25, "concentration": 0.20, "loops": 0.15},
    "norms": {"reciprocity": 0.30, "round_amount": 0.40, "concentration_floor": 0.15, "concentration_span": 0.35,
              "loops": 5},
    "refer_at": 40.0,
    "block_at": 75.0,
    "block_min_signals": 2,
    "block_on_signals": 3,        # three independent signals block regardless of the weighted score (evasion-robust)
    "signal_thresholds": {"reciprocity_7d": 0.25, "reciprocity_30d": 0.35, "round_amount": 0.30, "concentration": 0.50,
                          "loops": 3},
    "refer_min_signals": 2,       # or score >= refer_at with a non-concentration signal (B2B concentration alone: CLEAR)
    "window_days": 3,                       # a "fast" return (strongest evidence)
    "windows": (3, 7, 30),                  # multi-window reciprocity: delayed rings are still measured
    "window_weights": (1.0, 0.6, 0.3),      # how much a return in each band counts towards the score
    "max_cycle_len": 4,
    "max_ego_nodes": 300,
    "cycle_budget": 2000,
    "time_budget_s": 0.5,
    "on_us_suffixes": ("@paytm", "@ptyes", "@ptaxis", "@pthdfc", "@ptsbi"),  # Paytm handles incl. the @pt* PSP handles
    "calibration_note": "Weights and cut-offs are expert-set (not fitted on labelled fraud outcomes); "
                        "they are versioned here and must be validated on labelled cases before production.",
}
REVERSAL_KINDS = ("refund", "chargeback", "reversal")


def _round_mask(amounts: pd.Series) -> pd.Series:
    """Exact multiples of ₹1,000 (>= ₹1,000), tested on integer paise, not floats."""
    paise = (amounts * 100).round().astype("int64")
    return (paise >= 100_000) & (paise % 100_000 == 0)


def _matched_round_trip(ins: list[tuple[pd.Timestamp, float]], outs: list[tuple[pd.Timestamp, float]],
                        window: pd.Timedelta) -> float:
    """Value that went one way and came back the other way within `window` (FIFO, both directions)."""
    ev = sorted([(t, a, "in") for t, a in ins] + [(t, a, "out") for t, a in outs])
    open_: dict[str, deque] = {"in": deque(), "out": deque()}
    matched = 0.0
    for t, a, side in ev:
        other = open_["out" if side == "in" else "in"]
        while other and t - other[0][0] > window:
            other.popleft()
        rem = a
        while rem > 0 and other:
            ot, oa = other[0]
            m = min(rem, oa)
            matched += m
            rem -= m
            if m >= oa:
                other.popleft()
            else:
                other[0] = (ot, oa - m)
        if rem > 0:
            open_[side].append((t, rem))
    return matched


def _time_ordered(cycle: list[str], times: dict[tuple[str, str], list], window: pd.Timedelta) -> bool:
    """Is there a sequence of txns along the cycle, each leg after the previous and within `window`?"""
    legs = [(cycle[k], cycle[(k + 1) % len(cycle)]) for k in range(len(cycle))]
    for t0 in times[legs[0]]:
        t, ok = t0, True
        for leg in legs[1:]:
            ts = times[leg]
            i = bisect_left(ts, t)
            if i == len(ts) or ts[i] - t > window:
                ok = False
                break
            t = ts[i]
        if ok:
            return True
    return False


def analyze_transactions(df: pd.DataFrame, me: str, on_us_only: bool = True,
                         my_handles: tuple[str, ...] = ()) -> dict[str, Any]:
    """`my_handles`: every VPA/QR of the same merchant; they are merged into one ego node `me`."""
    cfg, t_start = CONFIG, time.perf_counter()
    window = pd.Timedelta(days=cfg["window_days"])
    if my_handles:
        alias = {h: me for h in my_handles}
        df = df.assign(payer=df["payer"].replace(alias), payee=df["payee"].replace(alias))
        df = df[df["payer"] != df["payee"]]  # transfers between the merchant's own handles are not trade
    kind = df["kind"] if "kind" in df.columns else pd.Series("inflow", index=df.index)
    rev = df[kind.isin(REVERSAL_KINDS)]
    trade = df[~kind.isin(REVERSAL_KINDS)]
    if on_us_only:
        touch = (trade["payer"] == me) | (trade["payee"] == me)
        both_on_us = trade["payer"].str.endswith(cfg["on_us_suffixes"]) & trade["payee"].str.endswith(cfg["on_us_suffixes"])
        trade = trade[touch | both_on_us]

    inflow = trade[trade["payee"] == me]
    outflow = trade[trade["payer"] == me]
    refunds_by_cp = rev[rev["payer"] == me].groupby("payee")["amount"].sum()
    in_by_cp = inflow.groupby("payer")["amount"].sum()
    net_in_by_cp = (in_by_cp - refunds_by_cp.reindex(in_by_cp.index, fill_value=0.0)).clip(lower=0.0)
    gmv = float(net_in_by_cp.sum()) or 1.0

    # reciprocity: value that round-trips with the same counterparty inside the time window
    cps = set(inflow["payer"]) & set(outflow["payee"])
    rt = {w: 0.0 for w in cfg["windows"]}
    if cps:
        ig = {k: g for k, g in inflow[inflow["payer"].isin(cps)].groupby("payer")}
        og = {k: g for k, g in outflow[outflow["payee"].isin(cps)].groupby("payee")}
        for cp in cps:
            ins, outs = list(zip(ig[cp]["ts"], ig[cp]["amount"])), list(zip(og[cp]["ts"], og[cp]["amount"]))
            for w in cfg["windows"]:
                rt[w] += _matched_round_trip(ins, outs, pd.Timedelta(days=w))
    rec = {w: min(1.0, v / gmv) for w, v in rt.items()}
    w3, w7, w30 = cfg["windows"]
    a3, a7, a30 = cfg["window_weights"]
    # banded: a fast return counts fully, a slower one partly (the 7d/30d values include the faster bands)
    reciprocity_ratio = min(1.0, a3 * rec[w3] + a7 * (rec[w7] - rec[w3]) + a30 * (rec[w30] - rec[w7]))
    return_flow_ratio = rec[w30]  # windowed: value paid back to the same handle within 30 days

    trade = trade.assign(_round=_round_mask(trade["amount"]))
    inflow = trade[trade["payee"] == me]
    round_amount_ratio = float(inflow["_round"].mean()) if len(inflow) else 0.0
    by_payer = net_in_by_cp.sort_values(ascending=False)
    payer_concentration_index = float(by_payer.head(5).sum() / gmv)

    # ---- bounded ego-net: the merchant plus the highest-volume counterparties (and their on-us neighbours) ----
    agg = trade.groupby(["payer", "payee"]).agg(weight=("amount", "sum"), count=("amount", "size"),
                                                round_count=("_round", "sum")).reset_index()
    G = nx.DiGraph()
    G.add_edges_from((u, v, {"weight": float(w), "count": int(c), "round_count": int(rc)})
                     for u, v, w, c, rc in zip(agg["payer"], agg["payee"], agg["weight"], agg["count"], agg["round_count"]))
    if me not in G:
        G.add_node(me)
    vol = defaultdict(float)
    for u, v, d in G.edges(data=True):
        vol[u] += d["weight"]
        vol[v] += d["weight"]
    hop1 = set(G.successors(me)) | set(G.predecessors(me))
    hop2 = {n for h in hop1 for n in (set(G.successors(h)) | set(G.predecessors(h)))}
    # two-way counterparties are always kept (decoy padding with high-volume one-way handles cannot push them out)
    two_way = sorted(set(G.successors(me)) & set(G.predecessors(me)), key=lambda n: -vol[n])
    rest = sorted(({me} | hop1 | hop2) - {me} - set(two_way), key=lambda n: -vol[n])
    ego = (two_way + rest)[: max(cfg["max_ego_nodes"], len(two_way))]
    E = G.subgraph([me] + ego).copy()

    times: dict[tuple[str, str], list] = defaultdict(list)
    ego_set = set(E.nodes)
    sub_tx = trade[trade["payer"].isin(ego_set) & trade["payee"].isin(ego_set)]
    for u, v, t in zip(sub_tx["payer"], sub_tx["payee"], sub_tx["ts"]):
        times[(u, v)].append(t)
    for k in times:
        times[k].sort()

    seen: set[frozenset] = set()
    cycles: list[list[str]] = []
    enumerated, truncated = 0, False
    for c in nx.simple_cycles(E, length_bound=cfg["max_cycle_len"]):
        enumerated += 1
        if enumerated > cfg["cycle_budget"] or time.perf_counter() - t_start > cfg["time_budget_s"]:
            truncated = True
            break
        if me not in c or len(c) < 2:
            continue
        k = c.index(me)
        c = c[k:] + c[:k]          # rotate to start at the merchant
        key = frozenset(c)
        if key in seen or not _time_ordered(c, times, window):
            continue
        seen.add(key)
        cycles.append(c)
    loop_nodes = {n for c in cycles for n in c}
    loop_edges = {(c[k], c[(k + 1) % len(c)]) for c in cycles for k in range(len(c))}
    # money that actually circulates on a loop is bounded by its thinnest leg
    loop_volume = min(gmv, sum(min(E[c[k]][c[(k + 1) % len(c)]]["weight"] for k in range(len(c))) for c in cycles))

    n = cfg["norms"]
    w = cfg["weights"]
    s = (w["reciprocity"] * min(1.0, reciprocity_ratio / n["reciprocity"])
         + w["round_amount"] * min(1.0, round_amount_ratio / n["round_amount"])
         + w["concentration"] * min(1.0, max(0.0, payer_concentration_index - n["concentration_floor"]) / n["concentration_span"])
         + w["loops"] * min(1.0, len(cycles) / n["loops"]))
    score = round(100 * s, 1)
    th = cfg["signal_thresholds"]
    signals = {"reciprocity": rec[w7] >= th["reciprocity_7d"] or rec[w30] >= th["reciprocity_30d"],
               "round_amount": round_amount_ratio >= th["round_amount"],
               "concentration": payer_concentration_index >= th["concentration"], "loops": len(cycles) >= th["loops"]}
    n_sig = sum(signals.values())
    if (score >= cfg["block_at"] and n_sig >= cfg["block_min_signals"]) or n_sig >= cfg["block_on_signals"]:
        decision = "BLOCK"
    elif (n_sig >= cfg["refer_min_signals"] or truncated
          or (score >= cfg["refer_at"] and any(v for k, v in signals.items() if k != "concentration"))):
        decision = "REFER"   # incomplete analysis (truncated) is never CLEAR
    else:
        decision = "CLEAR"

    reason_codes = []
    if signals["reciprocity"] or rec[w30] > 0.10:
        reason_codes.append({"code": "FG01_ROUND_TRIP", "text": f"Paid back to the same handle: {rec[w3] * 100:.0f}% of net "
                             f"collections within {w3} days, {rec[w7] * 100:.0f}% within {w7}, {rec[w30] * 100:.0f}% within {w30}"})
    if cycles:
        reason_codes.append({"code": "FG02_LOOPS", "text": f"{len(cycles)} distinct time-ordered money loop(s) through the merchant "
                             f"involving {len(loop_nodes) - 1} counterparty handle(s)"})
    if round_amount_ratio > 0.15:
        reason_codes.append({"code": "FG03_ROUND_AMOUNTS", "text": f"{round_amount_ratio * 100:.0f}% of collections are exact ₹1,000 multiples"})
    if payer_concentration_index > 0.35:
        reason_codes.append({"code": "FG04_CONCENTRATION", "text": f"Top-5 payers account for {payer_concentration_index * 100:.0f}% of net collections"})

    # ---- graph payload: the merchant, loop counterparties, top payers, suppliers ----
    out_payees = set(outflow["payee"])
    keep = {me} | loop_nodes | set(by_payer.head(14).index) | set(list(outflow["payee"].unique())[:6])
    sub = E.subgraph([k for k in keep if k in E])
    nodes = []
    for nd in sub.nodes:
        v = sum(d["weight"] for _, _, d in sub.in_edges(nd, data=True)) + sum(d["weight"] for _, _, d in sub.out_edges(nd, data=True))
        role = "merchant" if nd == me else ("loop_counterparty" if nd in loop_nodes else
               ("supplier" if nd in out_payees else "customer"))
        nodes.append({"id": tokenize(nd), "label": mask_upi(nd), "role": role, "volume": round(v, 2),
                      "is_suspicious": (nd in loop_nodes and nd != me) or (nd == me and bool(cycles))})
    edges = [{"source": tokenize(u), "target": tokenize(v), "amount": round(d["weight"], 2), "count": d["count"],
              "round_ratio": round(d["round_count"] / d["count"], 2), "is_suspicious": (u, v) in loop_edges}
             for u, v, d in sub.edges(data=True)]

    if truncated:
        reason_codes.append({"code": "FG05_INCOMPLETE", "text": "Loop search hit its compute budget: referred for manual review"})
    proof = [" → ".join(mask_upi(x) for x in c + [c[0]]) for c in sorted(cycles, key=len)[:5]]
    return {
        "model_version": cfg["version"],
        "reciprocity_ratio": round(reciprocity_ratio, 4),
        "return_flow_ratio": round(return_flow_ratio, 4),
        "reciprocity_by_window": {f"{w}d": round(v, 4) for w, v in rec.items()},
        "round_amount_ratio": round(round_amount_ratio, 4),
        "payer_concentration_index": round(payer_concentration_index, 4),
        "scc_count": sum(1 for c in nx.strongly_connected_components(E) if len(c) > 1 and me in c),
        "cycle_count": len(cycles),
        "loop_volume_inr": round(loop_volume, 2),
        "refunds_excluded_inr": round(float(rev["amount"].sum()) if len(rev) else 0.0, 2),
        "circular_fraud_score": score,
        "decision": decision,
        "is_fraud_flagged": decision == "BLOCK",
        "refer_for_review": decision == "REFER",
        "signals": signals,
        "reason_codes": reason_codes,
        "loop_proof": proof,
        "evidence": [r["text"] for r in reason_codes],
        "data_scope": ("Built from on-us Paytm legs and the merchant's own legs only; PSP-to-PSP legs are not visible to "
                       "Paytm and are excluded." if on_us_only else "All legs in the feed (synthetic: includes third-party legs)."),
        "governance": {"config_version": cfg["version"], "refer_at": cfg["refer_at"], "block_at": cfg["block_at"],
                       "block_min_signals": cfg["block_min_signals"], "note": cfg["calibration_note"]},
        "compute": {"ego_nodes": E.number_of_nodes(), "cycles_enumerated": enumerated, "truncated": truncated,
                    "ms": round((time.perf_counter() - t_start) * 1000, 1)},
        "graph": {"nodes": nodes, "edges": edges},
    }


@lru_cache(maxsize=512)
def _cached(persona_id: str, n_txns: int, last_ts: str) -> dict[str, Any]:
    p = PERSONAS[persona_id]
    return analyze_transactions(get_transactions(persona_id), p["upi"], my_handles=tuple(p.get("handles", ())))


def analyze_fraud(persona_id: str) -> dict[str, Any]:
    """Cached per merchant AND data version (txn count + last timestamp): new transactions invalidate the entry.
    In production this is a precomputed feature in a feature store, refreshed by a streaming job."""
    df = get_transactions(persona_id)
    return _cached(persona_id, len(df), str(df["ts"].max()) if len(df) else "")
