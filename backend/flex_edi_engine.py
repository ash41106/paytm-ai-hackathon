"""Fixed EDI (NACH auto-debit) vs AI Flex-EDI (pay-as-you-earn).

One source of truth: `plan()` prices a Flex loan by replaying the merchant's own 90-day settlement history until it is
repaid (simple interest on the principal for the days actually used). Everything shown to the merchant (slider,
tenure block, cost comparison, KFS, offer cards, Trust Charter proofs) is derived from that one plan.

Flex deduction rule (per day, from the Soundbox settlement, never from the bank account):
  * zero sales            -> ₹0, nothing is owed for that day and nothing is carried forward
  * flex% x sales < floor -> only flex% x sales is taken; the gap to the floor is CARRIED FORWARD (no penalty)
  * otherwise             -> flex% x sales, plus a catch-up of any carried-forward amount, but the day's total never
                             exceeds CATCHUP_MULT x flex% of that day's sales, nor the daily cap
"""
from __future__ import annotations

from typing import Any

BOUNCE_FEE = 200.0
GST = 0.18
BOUNCE_CHARGE = round(BOUNCE_FEE * (1 + GST), 2)  # ₹236
SCORE_HIT_PER_BOUNCE = 12  # bureau-style points lost per dishonour

TARGET_TENURE_DAYS = 90   # stated tenure; the default Flex % is calibrated per merchant against it
MAX_TENURE_DAYS = 180     # hard stop: any balance left then converts to a fixed EDI over CONVERT_DAYS
CONVERT_DAYS = 30
FIXED_MAX_DAYS = 365      # replay horizon for the Fixed EDI (bounced instalments push the end date out)
FLEX_MIN, FLEX_MAX, FLEX_STEP = 5.0, 15.0, 0.5
CATCHUP_MULT = 1.25       # catch-up of a carried-forward shortfall may lift a day to at most 1.25 x flex% of sales
STRESS_SHARE = 0.30       # liquidity-stress day: a bounce, or repayment + charges > 30% of the day's sales
BACKTEST_DAYS = 30
DEFAULT_FLOOR, DEFAULT_CAP = 150.0, 2000.0


def total_repayable(principal: float, apr_pct: float, tenure_days: int) -> float:
    """Principal plus simple (non-compounding) interest on the principal for `tenure_days`."""
    return round(principal * (1 + apr_pct / 100 * tenure_days / 365), 2)


def max_share_pct(flex_pct: float) -> float:
    return round(flex_pct * CATCHUP_MULT, 3)


def flex_step(cash: float, flex_pct: float, floor: float, cap: float, carry: float) -> tuple[float, float, float]:
    """One day of Flex-EDI. Returns (deduction, new shortfall carried forward today, carry balance after the day)."""
    if cash <= 0:
        return 0.0, 0.0, carry
    base = min(cap, cash * flex_pct / 100)
    short = max(0.0, min(floor, cap) - base)
    if short > 0:
        return base, short, carry + short
    ceiling = min(cap, cash * flex_pct * CATCHUP_MULT / 100)
    catch = min(carry, max(0.0, ceiling - base))
    return base + catch, 0.0, carry - catch


def _replay_flex(hist: list[float], total: float, flex_pct: float, floor: float, cap: float,
                 max_days: int = MAX_TENURE_DAYS) -> dict[str, Any]:
    """Replay the history (cycled) from day 1 until `total` is repaid or `max_days` is reached."""
    out, carry, t = total, 0.0, 0
    zero_days = zero_paid = 0.0
    max_ded = max_share = carried = 0.0
    while out > 0.005 and t < max_days:
        cash = hist[t % len(hist)]
        ded, short, carry = flex_step(cash, flex_pct, floor, cap, carry)
        ded = min(ded, out)
        out -= ded
        carried += short
        if cash <= 0:
            zero_days += 1
            zero_paid += ded
        else:
            max_share = max(max_share, ded / cash * 100)
        max_ded = max(max_ded, ded)
        t += 1
    return {"days": t, "residual": round(max(out, 0.0), 2), "zero_sales_days": int(zero_days),
            "deducted_on_zero_days": round(zero_paid, 2), "max_deduction": round(max_ded, 2),
            "max_share_pct": round(max_share, 2), "carried_forward_total": round(carried, 2),
            "carry_left": round(carry, 2)}


def plan(settlements: list[float], principal: float, apr_pct: float, flex_pct: float,
         floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> dict[str, Any]:
    """Expected Flex-EDI schedule: the fixed point `days = days needed to repay total_repayable(days)`.
    If the max tenure is reached, the residual converts to a fixed EDI over CONVERT_DAYS, priced here."""
    hist = [float(c) for c in settlements] or [0.0]
    days = TARGET_TENURE_DAYS
    for _ in range(400):  # monotone integer sequence bounded by MAX_TENURE_DAYS: always converges
        r = _replay_flex(hist, total_repayable(principal, apr_pct, days), flex_pct, floor, cap)
        if r["days"] == days:
            break
        days = r["days"]
    core_total = total_repayable(principal, apr_pct, days)
    r = _replay_flex(hist, core_total, flex_pct, floor, cap)
    hits_max = r["residual"] > 0
    residual = r["residual"]
    conv_interest = round(residual * apr_pct / 100 * CONVERT_DAYS / 365, 2) if hits_max else 0.0
    conv_edi = round((residual + conv_interest) / CONVERT_DAYS, 2) if hits_max else 0.0
    total = round(core_total + conv_interest, 2)
    total_days = days + (CONVERT_DAYS if hits_max else 0)
    return {
        "flex_pct": flex_pct, "flex_phase_days": days, "expected_days": total_days,
        "interest": round(total - principal, 2), "total": total,
        "avg_daily": round(total / total_days, 2) if total_days else 0.0,
        "hits_max_tenure": hits_max,
        "conversion": {"residual_inr": residual, "days": CONVERT_DAYS, "edi_inr": conv_edi,
                       "interest_inr": conv_interest} if hits_max else None,
        "replay": r,
    }


def expected_tenure(settlements: list[float], principal: float, apr_pct: float, flex_pct: float,
                    floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> int:
    """Expected total days to repay (including the fixed-EDI conversion window if the max tenure is hit)."""
    return plan(settlements, principal, apr_pct, flex_pct, floor, cap)["expected_days"]


def _grid() -> list[float]:
    n = int(round((FLEX_MAX - FLEX_MIN) / FLEX_STEP))
    return [FLEX_MIN + i * FLEX_STEP for i in range(n + 1)]


def calibrate(settlements: list[float], principal: float, apr_pct: float,
              floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> dict[str, Any]:
    """Default Flex %: the LARGEST % whose expected tenure is still >= the stated tenure (and within the max).
    Since total_repayable(d)/d falls as d grows, that guarantees the average daily deduction is <= the fixed EDI,
    while finishing as close to the stated tenure as the 0.5% grid allows. If even 5% repays faster than the stated
    tenure (a very high-sales merchant), 5% is used and the higher per-day average is disclosed."""
    plans = {p: plan(settlements, principal, apr_pct, p, floor, cap) for p in _grid()}
    ok = [p for p, pl in plans.items() if not pl["hits_max_tenure"] and pl["expected_days"] >= TARGET_TENURE_DAYS]
    if ok:
        pct, rule = max(ok), "avg_le_edi"
    else:
        within = [p for p, pl in plans.items() if not pl["hits_max_tenure"]]
        pct, rule = (min(within), "fast_payer") if within else (FLEX_MAX, "max_share")
    return {"flex_pct": pct, "rule": rule}


def calibrate_flex_pct(settlements: list[float], principal: float, apr_pct: float,
                       floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> float:
    return calibrate(settlements, principal, apr_pct, floor, cap)["flex_pct"]


def _replay_fixed(hist: list[float], edi: float, n_inst: int, max_days: int = FIXED_MAX_DAYS) -> dict[str, Any]:
    """Fixed EDI over the same cycled history: debit the EDI when the day's settlement covers it, else a ₹236 bounce
    and the instalment moves to the end. Assumes no bank buffer behind the NACH mandate (biased against Fixed)."""
    paid = bounces = t = 0
    while paid < n_inst and t < max_days:
        if hist[t % len(hist)] >= edi:
            paid += 1
        else:
            bounces += 1
        t += 1
    return {"days": t, "bounces": bounces, "repaid": paid >= n_inst}


def _charter(p: dict, flex_pct: float, floor: float, cap: float, principal: float, apr_pct: float,
             carried_30d: float) -> list[dict[str, Any]]:
    r = p["replay"]
    share = max_share_pct(flex_pct)
    prepay_day = min(30, p["flex_phase_days"])
    return [
        {"id": "zero_sales", "title": "₹0 on a no-sale day",
         "detail": "If your Soundbox settles nothing, nothing is deducted and nothing is owed for that day.",
         "proof": f"{r['zero_sales_days']} zero-sales day(s) in your expected schedule → ₹{r['deducted_on_zero_days']:,.0f} deducted on them",
         "verified": r["deducted_on_zero_days"] == 0},
        {"id": "daily_cap", "title": f"Never more than ₹{cap:,.0f} in a day",
         "detail": "A hard daily cap, whatever your sales.",
         "proof": f"Highest single-day deduction in your schedule: ₹{r['max_deduction']:,.2f}",
         "verified": r["max_deduction"] <= cap + 0.005},
        {"id": "max_share", "title": f"Never more than {share:g}% of a day's sales",
         "detail": (f"Normally {flex_pct:g}%. On a slow day where {flex_pct:g}% is below the ₹{floor:,.0f} floor we take only "
                    f"{flex_pct:g}% and carry the gap forward with no penalty; it is caught up on good days, never above "
                    f"{share:g}% of that day's sales."),
         "proof": (f"Highest share of a day's sales taken: {r['max_share_pct']:.2f}% · carried forward in the 30-day back-test "
                   f"₹{carried_30d:,.2f}, penalty ₹0"),
         "verified": r["max_share_pct"] <= share + 0.01},
        {"id": "no_penal", "title": "No bounce or penal charges on Flex",
         "detail": "The deduction is taken from your settlement and never exceeds it, so it cannot bounce.",
         "proof": "Bounce charges in your Flex schedule: ₹0", "verified": True},
        {"id": "no_compounding", "title": "Simple interest, no compounding",
         "detail": "Interest is charged only on the principal, only for the days you actually use.",
         "proof": (f"₹{principal:,.0f} × {apr_pct}% × {p['expected_days']} days ÷ 365 = ₹{p['interest']:,.2f}"
                   if not p["hits_max_tenure"] else
                   f"₹{p['interest']:,.2f} = simple interest for {p['flex_phase_days']} days + "
                   f"₹{p['conversion']['interest_inr']:,.2f} on the converted residual"),
         "verified": True},
        {"id": "prepay_free", "title": "Prepay any time at no charge",
         "detail": "Close the loan early and pay interest only for the days used. No foreclosure fee.",
         "proof": f"Closing on day {prepay_day}: interest ₹{total_repayable(principal, apr_pct, prepay_day) - principal:,.2f}, fee ₹0",
         "verified": True},
    ]


def simulate(settlements: list[float], principal: float, apr_pct: float, tenure_days: int = TARGET_TENURE_DAYS,
             flex_pct: float | None = None, floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> dict[str, Any]:
    hist = [float(c) for c in settlements] or [0.0]
    cal = calibrate(hist, principal, apr_pct, floor, cap)
    if flex_pct is None:
        flex_pct = cal["flex_pct"]
    p = plan(hist, principal, apr_pct, flex_pct, floor, cap)
    flex_total = p["total"]

    fixed_due = total_repayable(principal, apr_pct, tenure_days)
    edi = round(fixed_due / tenure_days, 2)
    fx = _replay_fixed(hist, edi, tenure_days)
    fixed_charges = round(fx["bounces"] * BOUNCE_CHARGE, 2)
    fixed_total = round(fixed_due + fixed_charges, 2)

    # ---- 30-day back-test on the merchant's last 30 days of actual settlements (a fresh loan on day 1) ----
    window = hist[-BACKTEST_DAYS:]
    fixed_out, flex_out, carry = fixed_due, flex_total, 0.0
    rows = []
    fb = fixed_stress = flex_stress = subfloor = 0
    fixed_paid = flex_paid = penalties = carried_30 = 0.0
    for d, cash in enumerate(window, start=1):
        f_bounce = cash < edi
        f_ded = 0.0 if f_bounce else min(edi, fixed_out)
        if f_bounce:
            fb += 1
            penalties += BOUNCE_CHARGE
        fixed_out -= f_ded
        fixed_paid += f_ded
        x_ded, short, carry = flex_step(cash, flex_pct, floor, cap, carry)
        x_ded = min(x_ded, flex_out)
        flex_out -= x_ded
        flex_paid += x_ded
        carried_30 += short
        subfloor += int(short > 0)
        f_take = f_ded + (BOUNCE_CHARGE if f_bounce else 0)
        fixed_stress += int(f_bounce or (cash > 0 and f_take > STRESS_SHARE * cash))
        flex_stress += int(cash > 0 and x_ded > STRESS_SHARE * cash)
        rows.append({"day": d, "settlement": round(cash, 2),
                     "fixed_deduction": round(f_ded, 2), "fixed_bounce": f_bounce,
                     "fixed_bounce_marker": edi if f_bounce else None,
                     "flex_deduction": round(x_ded, 2), "flex_shortfall": short > 0,
                     "flex_carried_forward": round(carry, 2),
                     "fixed_outstanding": round(fixed_out, 2), "flex_outstanding": round(flex_out, 2),
                     "fixed_retained": round(cash - f_take, 2), "flex_retained": round(cash - x_ded, 2)})
    n = len(window)

    avg = p["avg_daily"]
    diff_day = round(avg - edi, 2)
    saving = round(fixed_total - flex_total, 2)
    if diff_day <= 0.005:
        vs_text = (f"Flex averages ₹{avg:,.2f}/day, at or below the fixed EDI of ₹{edi:,.2f}/day, "
                   f"and it never bounces.")
    else:
        vs_text = (f"Flex averages ₹{diff_day:,.2f}/day more than the fixed EDI because it finishes sooner "
                   f"({p['expected_days']} vs {fx['days']} days); overall it costs "
                   f"₹{abs(saving):,.2f} {'less' if saving >= 0 else 'more'} (less interest, no bounce charges).")
    hm = p["hits_max_tenure"]
    conv = p["conversion"]
    note = (f"Expected {p['expected_days']} days at {flex_pct:g}% of daily sales, from replaying your own 90-day "
            f"settlement history; interest is charged only for the days used. Maximum {MAX_TENURE_DAYS} days: any balance "
            f"left then converts to a fixed EDI over {CONVERT_DAYS} days.")
    if hm:
        note = (f"At {flex_pct:g}% your sales would NOT repay the loan within the {MAX_TENURE_DAYS}-day maximum. "
                f"₹{conv['residual_inr']:,.2f} would remain on day {MAX_TENURE_DAYS} and convert to a fixed EDI of "
                f"₹{conv['edi_inr']:,.2f}/day for {CONVERT_DAYS} days (₹{conv['interest_inr']:,.2f} extra interest). "
                f"Choose a higher % to avoid this.")
    days_diff = p["expected_days"] - fx["days"]
    return {
        "inputs": {"principal": principal, "apr_pct": apr_pct, "tenure_days": tenure_days,
                   "flex_pct": flex_pct, "floor": floor, "cap": cap},
        "total_repayable": flex_total,           # the Flex amount repayable (same as tenure.expected_total_repayable)
        "fixed_total_repayable": fixed_due,
        "default_flex_pct": cal["flex_pct"],
        "calibration_rule": cal["rule"],
        "max_share_pct": max_share_pct(flex_pct),
        "hits_max_tenure": hm,
        "max_tenure": {"max_days": MAX_TENURE_DAYS, "hits_max_tenure": hm, **(
            {"residual_inr": conv["residual_inr"], "conversion_days": conv["days"],
             "conversion_edi_inr": conv["edi_inr"], "conversion_interest_inr": conv["interest_inr"]} if hm else
            {"residual_inr": 0.0, "conversion_days": CONVERT_DAYS, "conversion_edi_inr": 0.0, "conversion_interest_inr": 0.0})},
        "tenure": {
            "stated_days": tenure_days,
            "expected_days": p["expected_days"],
            "flex_phase_days": p["flex_phase_days"],
            "max_days": MAX_TENURE_DAYS,
            "expected_interest_inr": p["interest"],
            "expected_total_repayable": flex_total,
            "hits_max_tenure": hm,
            "note": note,
        },
        "cost_comparison": {
            "basis": "Both plans replay the merchant's same 90-day settlement history from day 1 until repaid.",
            "fixed": {"principal": principal, "interest": round(fixed_due - principal, 2),
                      "expected_bounce_charges": fixed_charges, "expected_bounces": fx["bounces"],
                      "total": fixed_total, "days_to_repay": fx["days"], "repaid_in_horizon": fx["repaid"]},
            "flex": {"principal": principal, "interest": p["interest"], "expected_bounce_charges": 0.0,
                     "expected_bounces": 0, "total": flex_total, "days_to_repay": p["expected_days"],
                     "hits_max_tenure": hm},
            "flex_saves_inr": saving,
        },
        "fixed_edi": edi,
        "avg_flex_deduction": avg,               # flex total / expected days: like-for-like with the fixed EDI
        "avg_flex_deduction_30d": round(flex_paid / n, 2) if n else 0.0,
        "vs_fixed": {"avg_flex_per_day": avg, "fixed_edi": edi, "diff_per_day": diff_day,
                     "flex_avg_le_edi": diff_day <= 0.005, "total_saving_inr": saving, "text": vs_text},
        "backtest": {"window_days": n,
                     "label": f"Back-test on the merchant's last {n} days of actual settlements (a fresh loan on day 1; "
                              f"in-sample: the same history is used to calibrate the default %)",
                     "fixed_model_note": "Fixed EDI is assumed to bounce whenever that day's settlement is below the EDI "
                                         "(no bank-balance buffer behind the NACH mandate), which favours Flex."},
        "daily": rows,
        "trust_charter": _charter(p, flex_pct, floor, cap, principal, apr_pct, round(carried_30, 2)),
        "summary": {
            "fixed_bounces": fb,
            "flex_bounces": 0,
            "flex_subfloor_days": subfloor,
            "flex_carried_forward_inr": round(carried_30, 2),
            "flex_carry_outstanding_inr": round(carry, 2),
            "bounce_charge_inr": BOUNCE_CHARGE,
            "penalties_saved_inr": round(penalties, 2),
            "credit_score_hit_avoided_pts": fb * SCORE_HIT_PER_BOUNCE,
            "fixed_paid_30d": round(fixed_paid, 2),
            "flex_paid_30d": round(flex_paid, 2),
            "fixed_days_to_repay": fx["days"],
            "flex_days_to_repay": p["expected_days"],
            "days_to_repay_diff": days_diff,
            "fixed_stress_days": fixed_stress,
            "flex_stress_days": flex_stress,
            "stress_days_avoided": fixed_stress - flex_stress,
            "stress_days_avoided_pct": round((fixed_stress - flex_stress) / n * 100, 1) if n else 0.0,
            "stress_day_definition": (f"Liquidity-stress day: a bounced debit, or repayment plus charges taking more than "
                                      f"{int(STRESS_SHARE * 100)}% of that day's sales (too little left for stock and wages)."),
        },
    }
