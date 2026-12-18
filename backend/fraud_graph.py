"""Circular-trading and mule-loop detector on a directed, weighted UPI money-flow graph."""
from __future__ import annotations

from functools import lru_cache
from typing import Any

import networkx as nx

from data_generator import PERSONAS, get_transactions
from security import mask_upi, tokenize


@lru_cache(maxsize=8)
def analyze_fraud(persona_id: str) -> dict[str, Any]:
    df = get_transactions(persona_id)
    me = PERSONAS[persona_id]["upi"]

    G = nx.DiGraph()
    for (u, v), g in df.groupby(["payer", "payee"]):
        G.add_edge(u, v, weight=float(g["amount"].sum()), count=int(len(g)),
                   round_count=int((g["amount"] % 1000 == 0).sum()))

    inflow = df[df["payee"] == me]
    outflow = df[df["payer"] == me]
    gmv = float(inflow["amount"].sum()) or 1.0

    # reciprocity: share of GMV from counterparties that the merchant also pays back
    out_cps = set(outflow["payee"])
    recip_in = float(inflow[inflow["payer"].isin(out_cps)]["amount"].sum())
    reciprocity_ratio = recip_in / gmv
    returned = float(outflow[outflow["payee"].isin(set(inflow["payer"]))]["amount"].sum())
    return_flow_ratio = returned / gmv

    round_amount_ratio = float(((inflow["amount"] % 1000 == 0) & (inflow["amount"] >= 1000)).mean())
    by_payer = inflow.groupby("payer")["amount"].sum().sort_values(ascending=False)
    payer_concentration_index = float(by_payer.head(5).sum() / gmv)

    sccs = [sorted(c) for c in nx.strongly_connected_components(G) if len(c) > 1]
    cycles = []
    for c in nx.simple_cycles(G, length_bound=4):
        if len(c) >= 2:
            cycles.append(c)
        if len(cycles) >= 60:
            break
    loop_nodes = {n for c in cycles for n in c}
    loop_edges = {(c[k], c[(k + 1) % len(c)]) for c in cycles for k in range(len(c))}
    loop_volume = sum(G[u][v]["weight"] for u, v in loop_edges if u == me or v == me) / 2

    s = (0.40 * min(1.0, reciprocity_ratio / 0.30)
         + 0.25 * min(1.0, round_amount_ratio / 0.40)
         + 0.20 * min(1.0, max(0.0, payer_concentration_index - 0.15) / 0.35)
         + 0.15 * (1.0 if cycles else 0.0))
    circular_fraud_score = round(100 * s, 1)
    is_fraud_flagged = circular_fraud_score >= 60

    # graph payload: the merchant, every loop node, the top legit payers and the suppliers
    keep = {me} | loop_nodes | set(by_payer.head(14).index) | set(outflow["payee"].unique()[:6])
    sub = G.subgraph(keep)
    nodes = []
    for n in sub.nodes:
        vol = sum(d["weight"] for _, _, d in sub.in_edges(n, data=True)) + sum(d["weight"] for _, _, d in sub.out_edges(n, data=True))
        role = "merchant" if n == me else ("colluder" if n in loop_nodes else
               ("supplier" if n in set(outflow["payee"]) else "customer"))
        nodes.append({"id": tokenize(n), "label": mask_upi(n), "role": role,
                      "volume": round(vol, 2), "is_suspicious": n in loop_nodes and n != me or (n == me and bool(cycles))})
    edges = []
    for u, v, d in sub.edges(data=True):
        edges.append({"source": tokenize(u), "target": tokenize(v), "amount": round(d["weight"], 2),
                      "count": d["count"], "round_ratio": round(d["round_count"] / d["count"], 2),
                      "is_suspicious": (u, v) in loop_edges})

    proof = [" → ".join(mask_upi(x) for x in c + [c[0]]) for c in sorted(cycles, key=len)[:5]]
    evidence = []
    if cycles:
        evidence.append(f"{len(cycles)} closed money loops (length 2–4) found across {len(loop_nodes) - 1} counter-party handles")
    if reciprocity_ratio > 0.1:
        evidence.append(f"{reciprocity_ratio * 100:.0f}% of GMV comes from handles the merchant pays back (₹{returned:,.0f} returned)")
    if round_amount_ratio > 0.15:
        evidence.append(f"{round_amount_ratio * 100:.0f}% of collections are round ₹1,000 / ₹5,000 multiples")
    if payer_concentration_index > 0.35:
        evidence.append(f"Top-5 payers account for {payer_concentration_index * 100:.0f}% of GMV")

    return {
        "reciprocity_ratio": round(reciprocity_ratio, 4),
        "return_flow_ratio": round(return_flow_ratio, 4),
        "round_amount_ratio": round(round_amount_ratio, 4),
        "payer_concentration_index": round(payer_concentration_index, 4),
        "scc_count": len(sccs),
        "cycle_count": len(cycles),
        "loop_volume_inr": round(loop_volume, 2),
        "circular_fraud_score": circular_fraud_score,
        "is_fraud_flagged": bool(is_fraud_flagged),
        "loop_proof": proof,
        "evidence": evidence,
        "graph": {"nodes": nodes, "edges": edges},
    }
