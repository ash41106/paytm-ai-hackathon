"""Paytm's P&L as LSP + distributor for PulseCredit loans: honest per-loan and annual unit economics.

Who pays what (all inside the borrower's all-in APR, which the KFS caps at 36%):
* the borrower pays the LENDER interest (APR) and a processing fee (0 on Bridge loans: waived by the lender);
* the lender pays PAYTM a distribution fee = a share of that processing fee + a share of the interest collected,
  and a collection/servicing fee on amounts collected through the Soundbox settlement split;
* Paytm bears: cost-to-serve per loan, scoring compute, and the DLG (default loss guarantee) payout up to dlg_pct
  of the portfolio (RBI DLG cap: 5%). Loans are off Paytm's balance sheet EXCEPT that DLG exposure.
Losses = Σ band share × band PD (from the live scorecard, annualised PD scaled to the tenure) × LGD × (1 − Flex effect).
Fraud-loss prevention and Soundbox retention are ILLUSTRATIVE, not part of net revenue.
"""
from __future__ import annotations

from typing import Any

CR = 1e7
DLG_CAP_PCT = 5.0
APR_CAP_PCT = 36.0
# approved-book mix by score band (HYPOTHESIS, to be validated on the live book); bands from scorecard_ml.POLICY
DEFAULT_BAND_MIX = {"750+": 0.30, "720+": 0.25, "680+": 0.20, "640+": 0.15, "600+": 0.10}
# cost-to-serve split (₹ per loan) for the default total; scaled proportionally to the input total
CTS_SPLIT = {"KYC / video-KYC": 60, "e-sign + e-stamp": 35, "Bureau pulls": 40, "Mandate (UPI-Autopay) set-up": 25,
             "Nudges (push + Soundbox voice)": 10, "Collections ops": 150, "Customer support": 120, "Cloud + monitoring": 60}
SCORING_COST_PER_ELIGIBLE = 6.0          # ₹ / eligible merchant / year (compute + bureau refresh)
# Scorecard PDs come from a synthetic training set, so they are calibrated UP until live vintages exist:
# base ×2.5, bear ×4, bull ×1.5. The Flex loss credit is taken in the BULL case only (no cohort evidence yet).
SCENARIOS = {
    "bear": {"set": {"pd_multiplier": 4.0, "flex_loss_reduction_pct": 0.0},
             "scale": {"offer_conversion_pct": 0.7, "cost_to_serve_inr": 1.3, "fee_share_pct": 0.8, "interest_share_pct": 0.8}},
    "base": {"set": {}, "scale": {}},
    "bull": {"set": {"pd_multiplier": 1.5, "flex_loss_reduction_pct": 20.0},
             "scale": {"offer_conversion_pct": 1.25, "cost_to_serve_inr": 0.85, "fee_share_pct": 1.1, "interest_share_pct": 1.1}},
}
CFO_PLAN = {"pd_multiplier": 3.0, "lgd_pct": 70.0, "flex_loss_reduction_pct": 0.0}
TORNADO_LEVERS = ("avg_loan_ticket_inr", "tenure_days", "apr_pct", "lender_fee_pct", "fee_share_pct", "interest_share_pct",
                  "collection_fee_pct", "offer_conversion_pct", "pd_multiplier", "lgd_pct", "dlg_pct", "cost_to_serve_inr",
                  "flex_loss_reduction_pct", "repeat_pct")


def band_pds(pd_at) -> dict[str, float]:
    """Annual PD per band at the band's mid-score, from the live scorecard's PD curve."""
    floors = [750, 720, 680, 640, 600]
    mids = {"750+": 775, "720+": 735, "680+": 700, "640+": 660, "600+": 620}
    return {b: float(pd_at(mids[b])) for b in mids if int(b[:3]) in floors}


def _per_loan(p: dict, pds: dict[str, float]) -> dict[str, float]:
    t = p["avg_loan_ticket_inr"]
    yrs = p["tenure_days"] / 365
    pd_annual = sum(p["band_mix"][b] * min(0.99, pds[b] * p["pd_multiplier"]) for b in p["band_mix"])
    pd_loan = 1 - (1 - pd_annual) ** yrs
    loss_rate = pd_loan * p["lgd_pct"] / 100 * (1 - p["flex_loss_reduction_pct"] / 100)
    bridge = p["bridge_share_pct"] / 100
    fee_borrower = t * p["lender_fee_pct"] / 100 * (1 - bridge)            # bridges: fee waived by the lender
    interest = t * p["apr_pct"] / 100 * yrs
    collected = (t + interest) * (1 - loss_rate)
    rev_fee = fee_borrower * p["fee_share_pct"] / 100
    rev_int = interest * (1 - loss_rate) * p["interest_share_pct"] / 100
    rev_coll = collected * p["collection_fee_pct"] / 100
    forgone_bridge = t * p["lender_fee_pct"] / 100 * bridge * p["fee_share_pct"] / 100
    dlg = min(p["dlg_pct"] / 100, loss_rate) * t   # per loan; the annual figure applies the cap at POOL level
    cts = p["cost_to_serve_inr"]
    net = rev_fee + rev_int + rev_coll - dlg - cts
    all_in_apr = (interest + t * p["lender_fee_pct"] / 100) / t / yrs * 100 if yrs else 0.0
    return {"pd_annual": pd_annual, "pd_loan": pd_loan, "loss_rate": loss_rate, "rev_fee": rev_fee, "rev_int": rev_int,
            "rev_coll": rev_coll, "forgone_bridge_fee": forgone_bridge, "dlg_payout": dlg, "cost_to_serve": cts,
            "net": net, "interest": interest, "borrower_fee": fee_borrower, "all_in_apr": all_in_apr}


def _annual(p: dict, pl: dict) -> dict[str, float]:
    eligible = p["active_soundbox_merchants"] * p["eligible_pct"] / 100
    borrowers = eligible * p["offer_conversion_pct"] / 100
    cycles = 1 + (365 / p["tenure_days"] - 1) * p["repeat_pct"] / 100      # first loan + repeat cycles in the year
    loans = borrowers * cycles
    disbursed = loans * p["avg_loan_ticket_inr"]
    scoring = eligible * SCORING_COST_PER_ELIGIBLE
    # pool-level DLG: Paytm pays min(DLG % × pool, Σ losses) for the year's pool
    pool_losses = disbursed * pl["loss_rate"]
    dlg_pool = min(p["dlg_pct"] / 100 * disbursed, pool_losses)
    revenue = loans * (pl["rev_fee"] + pl["rev_int"] + pl["rev_coll"])
    net = revenue - dlg_pool - loans * pl["cost_to_serve"] - scoring
    avg_outstanding = disbursed * p["tenure_days"] / 365 * 0.6                # Flex amortises: ~60% average balance
    dlg_capital = avg_outstanding * p["dlg_pct"] / 100
    return {"eligible": eligible, "borrowers": borrowers, "cycles": cycles, "loans": loans, "disbursed": disbursed,
            "scoring_cost": scoring, "net": net, "dlg_capital": dlg_capital, "revenue": revenue, "dlg_pool": dlg_pool,
            "pool_losses": pool_losses, "lender_bears": pool_losses - dlg_pool}


def model(p: dict, pd_at) -> dict[str, Any]:
    pds = band_pds(pd_at)
    pl = _per_loan(p, pds)
    an = _annual(p, pl)
    return {"pl": pl, "an": an, "pds": pds}


def _apply_scenario(p: dict, name: str) -> dict:
    q = dict(p)
    for k, v in SCENARIOS[name]["set"].items():
        q[k] = v
    for k, m in SCENARIOS[name]["scale"].items():
        q[k] = q[k] * m
    return q


def _solve(fn, lo: float, hi: float) -> float | None:
    """Root of a monotone fn on [lo, hi] by bisection, or None if no sign change."""
    flo, fhi = fn(lo), fn(hi)
    if flo == 0:
        return lo
    if (flo > 0) == (fhi > 0):
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if (fn(mid) > 0) == (flo > 0):
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def simulate(p: dict, pd_at, scenario: str = "base") -> dict[str, Any]:
    p = {**p, "band_mix": p.get("band_mix") or DEFAULT_BAND_MIX}
    q = _apply_scenario(p, scenario)
    m = model(q, pd_at)
    pl, an, pds = m["pl"], m["an"], m["pds"]
    cr = lambda x: round(x / CR, 2)  # noqa: E731
    loans = an["loans"]
    # ONE definition of net per loan: annual net (after pool-level DLG, cost to serve and allocated scoring) / loans.
    # The break-even loss rate is solved on that same net.
    _bm = _solve(lambda m: model({**q, "pd_multiplier": m}, pd_at)["an"]["net"], 1e-4, 200.0)
    be = model({**q, "pd_multiplier": _bm}, pd_at)["pl"]["loss_rate"] if _bm else None
    scoring_pl = an["scoring_cost"] / loans if loans else 0.0
    dlg_pl = an["dlg_pool"] / loans if loans else 0.0
    net_pl = an["net"] / loans if loans else 0.0
    ann = lambda lr, days: lr * 365 / days * 100  # noqa: E731  per-loan loss → annualised credit cost %
    scen = {}
    for name in SCENARIOS:
        sq = _apply_scenario(p, name)
        r = model(sq, pd_at)
        scen[name] = {"annual_net_cr": cr(r["an"]["net"]), "net_per_loan_inr": round(r["an"]["net"] / r["an"]["loans"], 2),
                      "loss_rate_pct": round(r["pl"]["loss_rate"] * 100, 3),
                      "annual_credit_cost_pct": round(ann(r["pl"]["loss_rate"], sq["tenure_days"]), 2),
                      "pd_multiplier": sq["pd_multiplier"], "flex_loss_reduction_pct": sq["flex_loss_reduction_pct"]}
    views = {}
    for label, over in (("model_scorecard", {"pd_multiplier": 1.0}), ("cfo_plan", CFO_PLAN)):
        vq = {**p, **over}  # views use the slider inputs, independent of the scenario toggle
        r = model(vq, pd_at)
        views[label] = {"annual_net_cr": cr(r["an"]["net"]), "net_per_loan_inr": round(r["an"]["net"] / r["an"]["loans"], 2),
                        "loss_rate_pct": round(r["pl"]["loss_rate"] * 100, 3),
                        "annual_credit_cost_pct": round(ann(r["pl"]["loss_rate"], vq["tenure_days"]), 2), **over}
    be_mult = _solve(lambda m: model({**q, "pd_multiplier": m}, pd_at)["an"]["net"], 0.01, 50.0)
    # levers to profit: the value each lever needs (others unchanged) for the CFO plan to break even
    cfo = {**p, **CFO_PLAN}
    levers = []
    for lever, lo_, hi_ in (("fee_share_pct", 0.0, 100.0), ("interest_share_pct", 0.0, 50.0),
                            ("collection_fee_pct", 0.0, 3.0), ("cost_to_serve_inr", 0.0, 5000.0),
                            ("avg_loan_ticket_inr", 5000.0, 500000.0)):
        v = _solve(lambda x: model({**cfo, lever: x}, pd_at)["an"]["net"], lo_, hi_)
        levers.append({"lever": lever, "current": round(cfo[lever], 2), "break_even_value": round(v, 2) if v is not None else None})
    base_net = an["net"]
    tornado = []
    for lever in TORNADO_LEVERS:
        lo = model({**q, lever: q[lever] * 0.8}, pd_at)["an"]["net"]
        hi = model({**q, lever: q[lever] * 1.2}, pd_at)["an"]["net"]
        tornado.append({"lever": lever, "low_cr": cr(lo - base_net), "high_cr": cr(hi - base_net),
                        "swing_cr": cr(abs(hi - lo))})
    tornado.sort(key=lambda r: -r["swing_cr"])
    cts_scale = q["cost_to_serve_inr"] / sum(CTS_SPLIT.values())
    illustrative_fraud = an["disbursed"] * 0.025 * q.get("fraud_graph_prevention_pct", 85) / 100
    return {
        "scenario": scenario,
        "per_loan": {
            "ticket_inr": round(q["avg_loan_ticket_inr"]), "tenure_days": round(q["tenure_days"]),
            "borrower_interest_inr": round(pl["interest"], 2), "borrower_processing_fee_inr": round(pl["borrower_fee"], 2),
            "all_in_apr_pct": round(pl["all_in_apr"], 2), "within_apr_cap": pl["all_in_apr"] <= APR_CAP_PCT,
            "paytm_fee_share_inr": round(pl["rev_fee"], 2), "paytm_interest_share_inr": round(pl["rev_int"], 2),
            "paytm_collection_fee_inr": round(pl["rev_coll"], 2), "bridge_fee_forgone_inr": round(pl["forgone_bridge_fee"], 2),
            "dlg_payout_inr": round(dlg_pl, 2), "cost_to_serve_inr": round(pl["cost_to_serve"], 2),
            "scoring_allocated_inr": round(scoring_pl, 2),
            "cost_to_serve_breakdown": {k: round(v * cts_scale, 2) for k, v in CTS_SPLIT.items()},
            "net_inr": round(net_pl, 2),
            "net_definition": "Net per loan = annual net ÷ loans, after pool-level DLG payout, cost to serve and allocated scoring cost.",
            "net_margin_bps_of_ticket": round(net_pl / q["avg_loan_ticket_inr"] * 10000, 1),
            "pd_annual_pct": round(pl["pd_annual"] * 100, 2), "pd_per_loan_pct": round(pl["pd_loan"] * 100, 3),
            "expected_loss_rate_pct": round(pl["loss_rate"] * 100, 3),
            "annual_credit_cost_pct": round(pl["loss_rate"] * 365 / q["tenure_days"] * 100, 2),
            "pd_multiplier": q["pd_multiplier"],
        },
        "annual": {
            "eligible_merchants": int(an["eligible"]), "borrowers": int(an["borrowers"]), "loans": int(loans),
            "cycles_per_borrower": round(an["cycles"], 2), "disbursed_cr": cr(an["disbursed"]),
            "revenue_cr": cr(an["revenue"]),
            "dlg_payout_cr": cr(an["dlg_pool"]), "pool_losses_cr": cr(an["pool_losses"]),
            "lender_bears_cr": cr(an["lender_bears"]),
            "paytm_share_of_losses_pct": round(an["dlg_pool"] / an["pool_losses"] * 100, 1) if an["pool_losses"] else 0.0, "cost_to_serve_cr": cr(loans * pl["cost_to_serve"]),
            "scoring_cost_cr": cr(an["scoring_cost"]), "net_cr": cr(an["net"]),
            "dlg_deposit_cash_cr": cr(an["dlg_capital"]),
            "dlg_topup_cash_cr": cr(an["dlg_pool"]),
            "dlg_cash_note": ("Cash Paytm posts with the lender: a DLG deposit of DLG % × the average outstanding pool, "
                              "topped up each year by the DLG payouts it absorbs."),
        },
        "waterfall": [
            {"name": "Fee share", "value": cr(loans * pl["rev_fee"])},
            {"name": "Interest share", "value": cr(loans * pl["rev_int"])},
            {"name": "Collection fee", "value": cr(loans * pl["rev_coll"])},
            {"name": "DLG payout", "value": -cr(an["dlg_pool"])},
            {"name": "Cost to serve", "value": -cr(loans * pl["cost_to_serve"])},
            {"name": "Scoring", "value": -cr(an["scoring_cost"])},
        ],
        "break_even": {
            "loss_rate_pct": round(be * 100, 3) if be is not None else None,
            "current_loss_rate_pct": round(pl["loss_rate"] * 100, 3),
            "headroom_x": round(be / pl["loss_rate"], 2) if be and pl["loss_rate"] else None,
            "note": ("Loss rate per loan at which net per loan (same definition) reaches zero." if be is not None else
                     f"Never: Paytm's loss is capped by the DLG at {q['dlg_pct']}% of the pool, below its revenue."),
        },
        "scenarios": scen,
        "views": views,
        "break_even_pd_multiplier": round(be_mult, 2) if be_mult else None,
        "levers_to_profit_cfo_plan": levers,
        "pd_calibration_note": ("Scorecard PDs are from synthetic training data: the base case multiplies them ×2.5 until "
                                "live vintages exist (bear ×4, bull ×1.5). The Flex loss credit is taken in the bull case only."),
        "tornado": tornado,
        "losses": {"band_mix": q["band_mix"], "band_pd_annual_pct": {b: round(v * 100, 2) for b, v in pds.items()},
                   "lgd_pct": q["lgd_pct"], "flex_loss_reduction_pct": q["flex_loss_reduction_pct"],
                   "flex_source": ("Estimated from the F3 back-test: Fixed EDI 7 bounces vs Flex 0 for Priya and 1 vs 0 for "
                                   "Ramesh in the last 30 days. Bounces are not defaults, so only a haircut share is "
                                   "credited; to be validated on live cohorts.")},
        "who_pays": [
            "Borrower → lender: interest (APR) + processing fee (Bridge: fee waived), all-in APR ≤ 36% per the KFS.",
            "Lender → Paytm: distribution fee = fee share + interest share, plus a collection fee on Soundbox-split collections.",
            f"Paytm → lender: DLG payout on losses up to {q['dlg_pct']}% (RBI cap {DLG_CAP_PCT}%).",
            "Paytm bears cost-to-serve and scoring; the loans are off Paytm's balance sheet except the DLG.",
        ],
        "illustrative": {
            "label": "ILLUSTRATIVE, not in net revenue, hypotheses to be validated",
            "partner_fraud_loss_avoided_cr": cr(illustrative_fraud),
            "fraud_assumption": "2.5% of disbursal attempted by GMV-inflation rings × graph catch rate (hypothesis)",
            "soundbox_retention_note": "Credit users may churn less from Soundbox rental; not quantified until a cohort study exists.",
        },
        "assumptions": {**{k: v for k, v in q.items() if k != "band_mix"},
                        "band_mix_source": "hypothesis (to be validated)", "pd_source": "live scorecard pd_at() at band mid-scores, annual, scaled to tenure",
                        "balance_sheet": f"Off balance sheet except DLG up to {q['dlg_pct']}% of the book"},
    }
