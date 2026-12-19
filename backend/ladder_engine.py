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
On-time week (from the F3 collections ledger): collected ≥ 90% of the expected weekly deduction from the F3 plan AND
the carried-forward balance did not rise over the week.
PAUSE (no step-up, progress saved): any forecast crunch, a run-rate more than 20% below the 90-day average, a fraud
review, or a missed week in the last 2. DOWNGRADE one rung: 2+ missed weeks in the last 8, or a bureau 90+ DPD flag.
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
ON_TIME_RATIO = 0.90
RUNRATE_DROP = 0.20


def band_index(score: int) -> int:
    for i, (lo, _) in enumerate(BANDS):
        if score >= lo:
            return i
    return len(BANDS) - 1


def weeks_from_ledger(rows: list[dict], expected_week_inr: float | None = None) -> list[dict]:
    """Weeks of the collections ledger (oldest first). On time = collected ≥ 90% of the expected weekly deduction (F3 plan)
    and the carry-forward balance did not rise during the week."""
    out = []
    for i in range(0, len(rows) - len(rows) % WEEK_BATCHES, WEEK_BATCHES):
        w = rows[i:i + WEEK_BATCHES]
        coll = sum(r["deduction_inr"] for r in w)
        carry_start = rows[i - 1]["carried_forward_inr"] if i else 0.0
        carry_end = w[-1]["carried_forward_inr"]
        exp = expected_week_inr or 0.0
        progress = coll / exp if exp else (1.0 if coll > 0 else 0.0)
        on_time = progress >= ON_TIME_RATIO and carry_end <= carry_start + 1.0
        out.append({"from": w[0]["batch_date"], "to": w[-1]["batch_date"], "collected_inr": round(coll, 2),
                    "expected_inr": round(exp, 2), "progress_pct": round(progress * 100, 1),
                    "carry_start_inr": round(carry_start, 2), "carry_end_inr": round(carry_end, 2), "on_time": on_time})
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
           bureau_dpd: bool, afford_ok: Callable[[float], bool], econ_ok: Callable[[float], bool]) -> dict[str, Any]:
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
            crit.append({"id": "on_time_weeks", "label": f"{r['weeks']} on-time weeks in a row (≥ 90% of the expected "
                         f"repayment, carry-forward not rising)", "current": st, "target": r["weeks"],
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
    if bureau_dpd or missed_8 >= 2:
        status = "DOWNGRADED"
        why.append("2+ missed weeks in the last 8" if missed_8 >= 2 else "bureau 90+ DPD flag")
        earned = max(0, earned - 1)
    pause = []
    if crunch:
        pause.append("a cash crunch is forecast in the next 14 days")
    if runrate30_monthly < (1 - RUNRATE_DROP) * avg90_monthly:
        pause.append(f"sales over the last 30 days are {100 * (1 - runrate30_monthly / avg90_monthly):.0f}% below the 90-day average")
    if refer:
        pause.append("the account is under fraud review")
    if missed_recent:
        pause.append("a missed repayment week in the last 2 weeks")
    if pause and status == "ACTIVE":
        status = "PAUSED"
    why += pause
    current = rungs[earned]
    nxt = next((r for r in rungs[earned + 1:]), None)
    if status == "PAUSED":
        headline = f"Paused while sales recover; progress saved ({st} on-time week(s) kept). Why: {'; '.join(pause)}."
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
                               "missed week in the last 2: no step-up, progress saved.",
                      "downgrade": "2+ missed weeks in the last 8 or a bureau 90+ DPD flag: down one rung, applied to the "
                                   "NEXT draw only, never to a balance already drawn.",
                      "caps": "Rung = its required score band's share (≤ 38%) × min(90-day avg, 30-day run-rate) monthly "
                              "sales; ≤ ₹5 lakh; Flex affordability on 20%-lower sales; Paytm net ≥ 0 under the F8 CFO plan."}}


def policy_table() -> list[dict[str, Any]]:
    return [{"rung": r["rung"], "name": r["name"], "score_band": "own" if r["bands_up"] == 0 else
             ("top (750+)" if r["bands_up"] >= 4 else f"+{r['bands_up']} band(s)"), "on_time_weeks": r["weeks"],
             "soundbox_active_min_of_30": r["active_min"],
             "gmv_growth_min_pct": r["growth_min"], "growth_note": "non-seasonal merchants only" if r["growth_min"] is not None else None}
            for r in RUNGS]
