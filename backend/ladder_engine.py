"""Credit Limit Ladder: a transparent, earned step-up so merchants keep using (and trusting) the credit.

Rungs (Entry is the approved policy limit, i.e. what the offers show):
    Entry    approved today
    Trusted  4 on-time weeks + Soundbox active ≥ 24/30 + score in the NEXT policy band
    Proven   8 on-time weeks + active ≥ 26/30 + score two bands up + sales growth ≥ 0% (non-seasonal merchants only)
    Anchor   12 on-time weeks + score in the top band (750+) + sales growth ≥ 5% (non-seasonal only)
Amount of a rung = the score band it requires (its share of monthly GMV, at most 38%) × a CONSERVATIVE sales basis:
    basis = min(90-day average monthly sales, last-30-day run-rate)    (no year-on-year data: no seasonal uplift)
so a rung never exceeds the share of the band the merchant's score qualifies for, and never outruns current sales.
Further caps: ₹5 lakh; Flex affordability (15% repays within 180 days on 20%-lower sales); economics (Paytm net ≥ 0
under the F8 CFO plan: PD ×3, LGD 70%, no Flex credit). Rounded down to ₹5,000.
On-time week (from the F3 collections ledger): Flex collected ≥ 95% of what was DUE that week, where due = the F3
flex_step on each day's ACTUAL net sales (so a slow week has a small due and is never "missed": Trust Charter).
PAUSE (no step-up, progress saved): any forecast crunch, a run-rate more than 20% below the 90-day average (low sales),
a fraud review, or a deduction failure in the last 2 weeks. DOWNGRADE one rung only on REAL failures: 2+ deduction
failures in the last 8 weeks, a bureau 90+ DPD flag, or an ops-confirmed sales diversion (at the bottom rung: PAUSED).
A downgrade applies to the NEXT draw only, never to a balance already drawn.
Growth for seasonal merchants (volatility index > 0.6) is NOT used: 90 days cannot separate season from trend, so the
score band decides instead.
"""
from __future__ import annotations

import math
from typing import Any, Callable

BANDS = [(750, 0.38), (720, 0.32), (680, 0.28), (640, 0.24), (600, 0.20)]  # = scorecard_ml.POLICY.limit_bands
RUNGS = [
    {"rung": 0, "name": "Entry", "bands_up": 0, "weeks": 0, "active_min": 0, "growth_min": None},
    {"rung": 1, "name": "Trusted", "bands_up": 1, "weeks": 4, "active_min": 24, "growth_min": None},
    {"rung": 2, "name": "Proven", "bands_up": 2, "weeks": 8, "active_min": 26, "growth_min": 0.0},
    {"rung": 3, "name": "Anchor", "bands_up": 9, "weeks": 12, "active_min": 26, "growth_min": 5.0},
]
TOP_SHARE, MAX_LIMIT, STEP = 0.38, 500_000, 5000
WEEK_BATCHES = 6
ON_TIME_RATIO = 0.95
RUNRATE_DROP = 0.20


def band_index(score: int) -> int:
    for i, (lo, _) in enumerate(BANDS):
        if score >= lo:
            return i
    return len(BANDS) - 1


def weeks_from_ledger(rows: list[dict], flex_pct: float | None = None, floor: float = 150.0, cap: float = 2000.0) -> list[dict]:
    """Weeks of the collections ledger (oldest first). DUE = Σ over the week of the F3 flex_step on each batch's ACTUAL
    net sales (incl. catch-up, never more than the outstanding). On time = collected ≥ 95% of due. Low sales lower
    the due itself (Trust Charter: ₹0 on no-sale days), so a slow week is never a missed week."""
    import flex_edi_engine as fx
    out, carry = [], 0.0
    for i in range(0, len(rows) - len(rows) % WEEK_BATCHES, WEEK_BATCHES):
        w = rows[i:i + WEEK_BATCHES]
        due = coll = 0.0
        for r in w:
            outstanding_before = r["outstanding_inr"] + r["deduction_inr"] if "outstanding_inr" in r else float("inf")
            if flex_pct is not None:
                d, _, carry = fx.flex_step(r["net_settlement_inr"], flex_pct, floor, cap, carry)
                due += min(d, outstanding_before)
            else:
                due += r["deduction_inr"]
            coll += r["deduction_inr"]
        ratio = coll / due if due > 0 else 1.0
        out.append({"from": w[0]["batch_date"], "to": w[-1]["batch_date"], "due_inr": round(due, 2),
                    "collected_inr": round(coll, 2), "progress_pct": round(ratio * 100, 1),
                    "sales_inr": round(sum(r["net_settlement_inr"] for r in w), 2), "on_time": ratio >= ON_TIME_RATIO})
    return out


def streak(weeks: list[dict]) -> int:
    n = 0
    for w in reversed(weeks):
        if not w["on_time"]:
            break
        n += 1
    return n


def ladder(base_limit: int, decision: str, score: int, avg90_monthly: float, runrate30_monthly: float,
           weeks: list[dict], growth_pct: float, seasonal: bool, active_30: int, crunch: bool, refer: bool,
           bureau_dpd: bool, afford_ok: Callable[[float], bool], econ_ok: Callable[[float], bool],
           diversion_confirmed: bool = False) -> dict[str, Any]:
    if base_limit <= 0 or decision not in ("AUTO_APPROVED", "APPROVED_FLEX_EDI", "APPROVED_STARTER"):
        return {"eligible": False, "reason": "No approved limit yet: the ladder starts after the first approval.",
                "rungs": [], "current": None, "next": None}
    basis = min(avg90_monthly, runrate30_monthly)
    own = band_index(score)
    st = streak(weeks)
    rungs = []
    for r in RUNGS:
        bi = max(0, own - r["bands_up"])
        lo, share = BANDS[bi]
        crit, capped = [], []
        if r["rung"] == 0:
            amt = base_limit
        else:
            raw = min(share, TOP_SHARE) * basis
            amt = math.floor(min(raw, MAX_LIMIT) / STEP) * STEP
            capped.append(f"score band {lo}+ ({share:.0%} of monthly sales) × conservative sales basis ₹{basis:,.0f}/month")
            while amt > base_limit and not (afford_ok(amt) and econ_ok(amt)):
                if "affordability / CFO-plan economics" not in capped:
                    capped.append("affordability / CFO-plan economics")
                amt -= STEP
            amt = max(int(amt), base_limit)  # a rung never shows less than the limit already approved
            crit.append({"id": "on_time_weeks", "label": f"{r['weeks']} on-time weeks in a row (Flex collected ≥ 95% of "
                         f"what was due on that week's actual sales)", "current": st, "target": r["weeks"],
                         "met": st >= r["weeks"], "progress_pct": round(min(100.0, st / r["weeks"] * 100), 1)})
            if r["active_min"]:
                crit.append({"id": "soundbox_active", "label": f"Soundbox active ≥ {r['active_min']} of the last 30 days",
                             "current": active_30, "target": r["active_min"], "met": active_30 >= r["active_min"],
                             "progress_pct": round(min(100.0, active_30 / r["active_min"] * 100), 1)})
            crit.append({"id": "score_band", "label": f"PulseCredit score ≥ {lo} (band {lo}+)", "current": score,
                         "target": lo, "met": score >= lo, "progress_pct": round(min(100.0, score / lo * 100), 1)})
            if r["growth_min"] is not None and not seasonal:
                crit.append({"id": "gmv_growth", "label": f"Sales growth ≥ {r['growth_min']:g}% (last 30 vs prior 30 days)",
                             "current": round(growth_pct, 1), "target": r["growth_min"], "met": growth_pct >= r["growth_min"],
                             "progress_pct": 100.0 if growth_pct >= r["growth_min"] else 0.0})
        rungs.append({"rung": r["rung"], "name": r["name"], "amount_inr": int(amt), "band_floor": lo if r["rung"] else None,
                      "criteria": crit, "all_met": all(c["met"] for c in crit), "capped_by": capped,
                      "uplift": amt > base_limit})
    earned = 0
    for r in rungs[1:]:
        if r["all_met"] and r["amount_inr"] > rungs[earned]["amount_inr"]:
            earned = r["rung"]
        elif not r["all_met"]:
            break
    missed_recent = sum(1 for w in weeks[-2:] if not w["on_time"])
    missed_8 = sum(1 for w in weeks[-8:] if not w["on_time"])
    status, why = "ACTIVE", []
    failures = ([f"{missed_8} deduction failures in the last 8 weeks"] if missed_8 >= 2 else []) + \
        (["bureau 90+ DPD flag"] if bureau_dpd else []) + (["confirmed sales diversion"] if diversion_confirmed else [])
    if failures:  # real failures only; low sales never downgrade (they only pause)
        why += failures
        if earned > 0:
            status = "DOWNGRADED"
            earned -= 1
        else:
            status = "PAUSED"   # already at the bottom rung: nothing to step down from
    pause = []
    if crunch:
        pause.append("a cash crunch is forecast in the next 14 days")
    if runrate30_monthly < (1 - RUNRATE_DROP) * avg90_monthly:
        pause.append(f"sales over the last 30 days are {100 * (1 - runrate30_monthly / avg90_monthly):.0f}% below the 90-day average")
    if refer:
        pause.append("the account is under fraud review")
    if missed_recent and not failures:
        pause.append("a deduction failure in the last 2 weeks")
    if pause and status == "ACTIVE":
        status = "PAUSED"
    why += pause
    current = rungs[earned]
    nxt = next((r for r in rungs[earned + 1:]), None)
    if status == "PAUSED":
        headline = f"Paused; progress saved ({st} on-time week(s) kept). Why: {'; '.join(why)}."
    elif status == "DOWNGRADED":
        headline = (f"Stepped down one rung ({'; '.join(why)}). This applies to your NEXT draw only, never to the "
                    f"balance you already drew.")
    elif nxt is None:
        headline = "Top rung reached."
    elif not nxt["uplift"]:
        headline = (f"No step-up available yet: {nxt['name']} is capped by {'; '.join(nxt['capped_by'])}. "
                    f"Higher sales or a higher score band raise it.")
    else:
        missing = [c for c in nxt["criteria"] if not c["met"]]
        parts = [f"{c['target'] - c['current']} more on-time week(s)" if c["id"] == "on_time_weeks" else
                 f"{c['target'] - c['current']} more active day(s)" if c["id"] == "soundbox_active" else
                 f"score {c['target']}+" if c["id"] == "score_band" else f"sales growth ≥ {c['target']:g}%" for c in missing]
        headline = f"{' + '.join(parts) or 'All criteria met'} → ₹{nxt['amount_inr']:,} ({nxt['name']})"
    return {"eligible": True, "status": status, "status_reasons": why, "on_time_streak_weeks": st, "weeks": weeks[-12:],
            "current": {k: current[k] for k in ("rung", "name", "amount_inr")}, "next": nxt, "rungs": rungs,
            "headline": headline,
            "basis": {"avg90_monthly_inr": round(avg90_monthly, 2), "runrate30_monthly_inr": round(runrate30_monthly, 2),
                      "conservative_basis_inr": round(basis, 2), "seasonal_merchant": seasonal,
                      "growth_note": ("Growth not used: seasonal merchant and no year-on-year data; the score band decides."
                                      if seasonal else "Growth = last 30 vs prior 30 days (non-seasonal merchant).")},
            "rules": {"pause": "Any forecast crunch, sales run-rate > 20% below the 90-day average, fraud review, or a "
                               "deduction failure in the last 2 weeks: no step-up, progress saved.",
                      "downgrade": "Only real failures (2+ deduction failures in 8 weeks, a bureau 90+ DPD flag, or an "
                                   "ops-confirmed sales diversion): down one rung, applied to the NEXT draw only, never to a "
                                   "balance already drawn. Low sales only pause.",
                      "caps": "Rung = its required score band's share (≤ 38%) × min(90-day avg, 30-day run-rate) monthly "
                              "sales; ≤ ₹5 lakh; Flex affordability on 20%-lower sales; Paytm net ≥ 0 under the F8 CFO plan."}}


def policy_table() -> list[dict[str, Any]]:
    return [{"rung": r["rung"], "name": r["name"], "score_band": "own" if r["bands_up"] == 0 else
             ("top (750+)" if r["bands_up"] >= 4 else f"+{r['bands_up']} band(s)"), "on_time_weeks": r["weeks"],
             "soundbox_active_min_of_30": r["active_min"],
             "gmv_growth_min_pct": r["growth_min"], "growth_note": "non-seasonal merchants only" if r["growth_min"] is not None else None}
            for r in RUNGS]
