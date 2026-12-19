"""Credit Limit Ladder: a transparent, earned step-up on top of the policy limit (the "keep using" engine).

Rungs are uplifts on the merchant's BASE policy limit (score band × monthly GMV, see scorecard_ml.POLICY):
    Entry   ×1.00  approved today (what the offers show)
    Trusted ×1.15  4 on-time Flex weeks + Soundbox active ≥ 24 of the last 30 days
    Proven  ×1.30  8 on-time weeks + GMV growth ≥ 0% (last 30 vs prior 30 days) + active ≥ 26/30
    Anchor  ×1.50  12 on-time weeks + GMV growth ≥ +5% + score ≥ 720
Every rung is capped by: the top policy share of monthly GMV (38%), the ₹5 lakh policy maximum, affordability (the Flex
plan at 15% must still repay inside 180 days on sales 20% lower) and economics (Paytm net per loan ≥ 0 at the F8 base
case). Amounts are rounded DOWN to ₹5,000. An "on-time week" comes from the real collections ledger (F3): money was
collected, no backup-mandate trigger, carried-forward ≤ 2 × the carry trigger.
Freeze (no step-up) on: fraud REFER, a missed week in the last 2, or a forecast crunch bigger than the whole limit.
Downgrade one rung on: 2+ missed weeks in the last 8, or a bureau 90+ DPD flag.
"""
from __future__ import annotations

import math
from typing import Any, Callable

RUNGS = [
    {"rung": 0, "name": "Entry", "mult": 1.00, "weeks": 0, "active_min": 0, "growth_min": None, "score_min": None},
    {"rung": 1, "name": "Trusted", "mult": 1.15, "weeks": 4, "active_min": 24, "growth_min": None, "score_min": None},
    {"rung": 2, "name": "Proven", "mult": 1.30, "weeks": 8, "active_min": 26, "growth_min": 0.0, "score_min": None},
    {"rung": 3, "name": "Anchor", "mult": 1.50, "weeks": 12, "active_min": 26, "growth_min": 5.0, "score_min": 720},
]
TOP_GMV_SHARE = 0.38
MAX_LIMIT = 500_000
STEP = 5000
WEEK_BATCHES = 6          # T+1 payout batches per week (no Sunday payouts)
CARRY_OK = 2 * 150.0


def weeks_from_ledger(rows: list[dict]) -> list[dict]:
    """Group collection-ledger rows (oldest first) into weeks and judge each one."""
    out = []
    for i in range(0, len(rows) - len(rows) % WEEK_BATCHES, WEEK_BATCHES):
        w = rows[i:i + WEEK_BATCHES]
        sales = sum(r["net_settlement_inr"] for r in w)
        coll = sum(r["deduction_inr"] for r in w)
        carry = max(r["carried_forward_inr"] for r in w)
        on_time = (coll > 0 or sales == 0) and carry <= CARRY_OK
        out.append({"from": w[0]["batch_date"], "to": w[-1]["batch_date"], "collected_inr": round(coll, 2),
                    "max_carry_inr": round(carry, 2), "on_time": on_time, "had_sales": sales > 0})
    return out


def streak(weeks: list[dict]) -> int:
    n = 0
    for w in reversed(weeks):
        if not w["on_time"]:
            break
        n += 1
    return n


def _cap(base: float, mult: float, monthly_gmv: float, afford_ok: Callable[[float], bool],
         econ_ok: Callable[[float], bool]) -> tuple[int, list[str]]:
    want = base * mult
    caps = {"policy share (38% of monthly GMV)": TOP_GMV_SHARE * monthly_gmv, "policy maximum": MAX_LIMIT}
    amt = min([want] + list(caps.values()))
    binding = [k for k, v in caps.items() if v <= want]
    amt = math.floor(amt / STEP) * STEP
    while amt > base and not (afford_ok(amt) and econ_ok(amt)):
        if "affordability / economics" not in binding:
            binding.append("affordability / economics")
        amt -= STEP
    return int(max(amt, base)), binding


def ladder(base_limit: int, decision: str, score: int, monthly_gmv: float, weeks: list[dict], growth_pct: float,
           active_30: int, crunch_gap: float, refer: bool, bureau_dpd: bool,
           afford_ok: Callable[[float], bool], econ_ok: Callable[[float], bool]) -> dict[str, Any]:
    if base_limit <= 0 or decision not in ("AUTO_APPROVED", "APPROVED_FLEX_EDI", "APPROVED_STARTER"):
        return {"eligible": False, "reason": "No approved limit yet: the ladder starts after the first approval.",
                "rungs": [], "current": None, "next": None}
    st = streak(weeks)
    missed_recent = sum(1 for w in weeks[-2:] if not w["on_time"])
    missed_8 = sum(1 for w in weeks[-8:] if not w["on_time"])
    rungs = []
    for r in RUNGS:
        amt, binding = _cap(base_limit, r["mult"], monthly_gmv, afford_ok, econ_ok) if r["rung"] else (base_limit, [])
        crit = []
        if r["weeks"]:
            crit.append({"id": "on_time_weeks", "label": f"{r['weeks']} on-time Flex repayment weeks in a row",
                         "current": st, "target": r["weeks"], "met": st >= r["weeks"],
                         "progress_pct": round(min(100.0, st / r["weeks"] * 100), 1)})
        if r["active_min"]:
            crit.append({"id": "soundbox_active", "label": f"Soundbox active ≥ {r['active_min']} of the last 30 days",
                         "current": active_30, "target": r["active_min"], "met": active_30 >= r["active_min"],
                         "progress_pct": round(min(100.0, active_30 / r["active_min"] * 100), 1)})
        if r["growth_min"] is not None:
            crit.append({"id": "gmv_growth", "label": f"UPI sales growth ≥ {r['growth_min']:g}% (last 30 vs prior 30 days)",
                         "current": round(growth_pct, 1), "target": r["growth_min"], "met": growth_pct >= r["growth_min"],
                         "progress_pct": 100.0 if growth_pct >= r["growth_min"] else 0.0})
        if r["score_min"]:
            crit.append({"id": "score", "label": f"PulseCredit score ≥ {r['score_min']}", "current": score,
                         "target": r["score_min"], "met": score >= r["score_min"],
                         "progress_pct": round(min(100.0, score / r["score_min"] * 100), 1)})
        rungs.append({"rung": r["rung"], "name": r["name"], "uplift_pct": round((r["mult"] - 1) * 100),
                      "amount_inr": amt, "criteria": crit, "all_met": all(c["met"] for c in crit),
                      "capped_by": binding})
    earned = 0
    for r in rungs[1:]:
        if r["all_met"]:
            earned = r["rung"]
        else:
            break
    status, why = "ACTIVE", []
    if bureau_dpd or missed_8 >= 2:
        status = "DOWNGRADED"
        why.append("2+ missed weeks in the last 8" if missed_8 >= 2 else "bureau 90+ DPD flag")
        earned = max(0, earned - 1)
    frozen_reasons = []
    if refer:
        frozen_reasons.append("account under fraud review")
    if missed_recent:
        frozen_reasons.append("a missed repayment week in the last 2 weeks")
    if crunch_gap > base_limit:
        frozen_reasons.append("a forecast cash crunch larger than the whole limit (more credit would not be affordable)")
    if frozen_reasons and status == "ACTIVE":
        status = "FROZEN"
    why += frozen_reasons
    current = rungs[earned]
    nxt = rungs[earned + 1] if earned + 1 < len(rungs) else None
    headline = None
    if nxt and status == "ACTIVE":
        if nxt["amount_inr"] <= current["amount_inr"]:
            headline = (f"You are at the policy ceiling for your sales ({', '.join(nxt['capped_by']) or 'caps'}); "
                        f"the next rung grows with your monthly UPI sales.")
        else:
            missing = [c for c in nxt["criteria"] if not c["met"]]
            parts = []
            for c in missing:
                if c["id"] == "on_time_weeks":
                    parts.append(f"{c['target'] - c['current']} more week(s) of on-time repayment")
                elif c["id"] == "soundbox_active":
                    parts.append(f"{c['target'] - c['current']} more active Soundbox day(s) in 30")
                elif c["id"] == "gmv_growth":
                    parts.append(f"sales growth of {c['target']:g}% or more")
                else:
                    parts.append(f"score {c['target']}+")
            headline = f"{' + '.join(parts) or 'All criteria met'} → ₹{nxt['amount_inr']:,} ({nxt['name']})"
    elif status != "ACTIVE":
        headline = f"Ladder {status.lower()}: {'; '.join(why)}. It resumes automatically once the condition clears."
    return {"eligible": True, "status": status, "status_reasons": why, "on_time_streak_weeks": st,
            "weeks": weeks[-12:], "current": {k: current[k] for k in ("rung", "name", "amount_inr")},
            "next": nxt, "rungs": rungs, "headline": headline,
            "rules": {"freeze": "Fraud review, a missed week in the last 2, or a forecast crunch > the whole limit: no step-up.",
                      "downgrade": "2+ missed weeks in the last 8, or a bureau 90+ DPD flag: down one rung.",
                      "caps": "38% of monthly GMV (top policy band), ₹5 lakh maximum, Flex affordability on 20%-lower sales, "
                              "and Paytm net per loan ≥ 0 at the unit-economics base case."}}


def policy_table() -> list[dict[str, Any]]:
    return [{"rung": r["rung"], "name": r["name"], "uplift_pct": round((r["mult"] - 1) * 100), "on_time_weeks": r["weeks"],
             "soundbox_active_min_of_30": r["active_min"], "gmv_growth_min_pct": r["growth_min"], "score_min": r["score_min"]}
            for r in RUNGS]
