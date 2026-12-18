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

import math
import random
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
STRESS_NEED_SHARE = 0.85  # a day's working-capital need = 85% of the merchant's own median daily settlement
STRESS_HAIRCUT = 0.80     # calibration guard: the default % must also repay within the max on sales 20% lower
MIN_HISTORY_DAYS = 60     # below this the history is "thin": a heavier 0.70 haircut is used for the guard
THIN_HAIRCUT = 0.70
EL_PATHS, EL_BLOCK, EL_SEED, EL_LGD = 200, 7, 7, 0.65
EL_SLOW_SHARE = 0.5       # half of the bootstrap paths include a 30-day slow period at 50% of sales  # bootstrap paths, block length, seed, loss given default
BACKTEST_DAYS = 30
DEFAULT_FLOOR, DEFAULT_CAP = 150.0, 2000.0


def total_repayable(principal: float, apr_pct: float, tenure_days: int) -> float:
    """Principal plus simple (non-compounding) interest on the principal for `tenure_days`."""
    return round(principal * (1 + apr_pct / 100 * tenure_days / 365), 2)


def max_share_pct(flex_pct: float) -> float:
    """The promised (and enforced) ceiling on any day's deduction as a % of that day's sales: 1.25 x flex%,
    rounded DOWN to 1 decimal so the promise is a clean number the engine can never exceed."""
    return math.floor(flex_pct * CATCHUP_MULT * 10 + 1e-9) / 10


def flex_step(cash: float, flex_pct: float, floor: float, cap: float, carry: float) -> tuple[float, float, float]:
    """One day of Flex-EDI. Returns (deduction, new shortfall carried forward today, carry balance after the day)."""
    if cash <= 0:
        return 0.0, 0.0, carry
    base = min(cap, cash * flex_pct / 100)
    short = max(0.0, min(floor, cap) - base)
    if short > 0:
        return base, short, carry + short
    ceiling = min(cap, cash * max_share_pct(flex_pct) / 100)
    catch = min(carry, max(0.0, ceiling - base))
    return base + catch, 0.0, carry - catch


def _replay_flex(hist: list[float], total: float, flex_pct: float, floor: float, cap: float,
                 max_days: int = MAX_TENURE_DAYS, record: bool = False) -> dict[str, Any]:
    """Replay the history (cycled) from day 1 until `total` is repaid or `max_days` is reached."""
    out, carry, t = total, 0.0, 0
    zero_days = zero_paid = 0.0
    max_ded = max_share = carried = 0.0
    deds: list[float] = []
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
        if record:
            deds.append(ded)
        t += 1
    return {"days": t, "residual": round(max(out, 0.0), 2), "zero_sales_days": int(zero_days),
            "deducted_on_zero_days": round(zero_paid, 2), "max_deduction": round(max_ded, 2),
            "max_share_pct": round(max_share, 2), "carried_forward_total": round(carried, 2),
            "carry_left": round(carry, 2), "deductions": deds}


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


def haircut_history(settlements: list[float]) -> tuple[list[float], float]:
    h = [float(c) for c in settlements]
    cut = THIN_HAIRCUT if len(h) < MIN_HISTORY_DAYS else STRESS_HAIRCUT
    return [c * cut for c in h], cut


def calibrate(settlements: list[float], principal: float, apr_pct: float,
              floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> dict[str, Any]:
    """Default Flex %: the LARGEST % whose expected tenure is still >= the stated tenure (so the average daily
    deduction is <= the fixed EDI, since total_repayable(d)/d falls as d grows) AND which still repays inside the
    180-day max on a stressed history (sales cut 20%, or 30% if the history is under 60 days).
    If no % meets both, the smallest % that survives the stress is used and the higher per-day average is disclosed."""
    stressed, cut = haircut_history(settlements)
    plans = {p: plan(settlements, principal, apr_pct, p, floor, cap) for p in _grid()}
    survives = {p: not plan(stressed, principal, apr_pct, p, floor, cap)["hits_max_tenure"] for p in _grid()}
    ok = [p for p, pl in plans.items() if survives[p] and not pl["hits_max_tenure"]
          and pl["expected_days"] >= TARGET_TENURE_DAYS]
    if ok:
        pct, rule = max(ok), "avg_le_edi"
    else:
        within = [p for p in _grid() if survives[p] and not plans[p]["hits_max_tenure"]]
        pct, rule = (min(within), "fast_payer") if within else (FLEX_MAX, "max_share")
    sp = plan(stressed, principal, apr_pct, pct, floor, cap)
    return {"flex_pct": pct, "rule": rule, "haircut": cut, "stressed_days": sp["expected_days"],
            "stressed_hits_max": sp["hits_max_tenure"], "thin_history": len(settlements) < MIN_HISTORY_DAYS}


def calibrate_flex_pct(settlements: list[float], principal: float, apr_pct: float,
                       floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> float:
    return calibrate(settlements, principal, apr_pct, floor, cap)["flex_pct"]


def _replay_fixed(hist: list[float], edi: float, n_inst: int, max_days: int = FIXED_MAX_DAYS,
                  buffer: float = 0.0) -> dict[str, Any]:
    """Fixed EDI over the same cycled history: debit the EDI when the day's settlement (plus an optional bank buffer,
    refilled from surplus up to `buffer`) covers it, else a ₹236 bounce and the instalment moves to the end.
    buffer=0 is the no-bank-balance assumption (biased against Fixed); the sensitivity row uses buffer = 1 EDI."""
    paid = bounces = t = 0
    bal = buffer
    while paid < n_inst and t < max_days:
        cash = hist[t % len(hist)]
        if cash + bal >= edi:
            paid += 1
            bal = min(buffer, bal + cash - edi)
        else:
            bounces += 1
            bal = min(buffer, bal + cash)
        t += 1
    return {"days": t, "bounces": bounces, "repaid": paid >= n_inst}


def out_of_sample(settlements: list[float], principal: float, apr_pct: float,
                  floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> dict[str, Any] | None:
    """Calibrate on days 1-60 only, then replay that loan on the unseen days 61-90 (cycled)."""
    h = [float(c) for c in settlements]
    if len(h) < 75:
        return None
    train, test = h[:60], h[60:]
    pct = calibrate_flex_pct(train, principal, apr_pct, floor, cap)
    pred = plan(train, principal, apr_pct, pct, floor, cap)
    real = _replay_flex(test, pred["total"] - (pred["conversion"] or {}).get("interest_inr", 0.0), pct, floor, cap)
    real_days = real["days"] + (CONVERT_DAYS if real["residual"] > 0 else 0)
    return {"train_days": "1-60", "test_days": f"61-{len(h)}", "flex_pct": pct, "predicted_days": pred["expected_days"],
            "realised_days": real_days, "error_days": real_days - pred["expected_days"],
            "realised_hits_max": real["residual"] > 0}


def expected_loss(settlements: list[float], principal: float, apr_pct: float, flex_pct: float, total: float,
                  floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> dict[str, Any]:
    """Seeded 7-day block bootstrap of the history (half the paths with a 30-day slow period at 50% of sales): the share of paths that leave a balance on day 180, the mean
    residual on those paths, and EL = P(residual) x mean residual x LGD (assumed 65%, the conversion-phase loss)."""
    h = [float(c) for c in settlements] or [0.0]
    rng = random.Random(EL_SEED)
    blocks = [h[i:i + EL_BLOCK] for i in range(0, len(h), EL_BLOCK)]
    hits, res = 0, []
    for _ in range(EL_PATHS):
        path: list[float] = []
        while len(path) < MAX_TENURE_DAYS:
            path.extend(rng.choice(blocks))
        path = path[:MAX_TENURE_DAYS]
        if rng.random() < EL_SLOW_SHARE:  # slow-period stress: a 30-day stretch at half the sales (off-season)
            k = rng.randrange(0, MAX_TENURE_DAYS - 30)
            path[k:k + 30] = [c * 0.5 for c in path[k:k + 30]]
        r = _replay_flex(path, total, flex_pct, floor, cap)
        if r["residual"] > 0:
            hits += 1
            res.append(r["residual"])
    p_hit = hits / EL_PATHS
    mean_res = sum(res) / len(res) if res else 0.0
    el = p_hit * mean_res * EL_LGD
    return {"paths": EL_PATHS, "block_days": EL_BLOCK, "p_residual_at_max": round(p_hit, 3),
            "mean_residual_inr": round(mean_res, 2), "slow_period_share": EL_SLOW_SHARE, "lgd_assumed": EL_LGD, "expected_loss_inr": round(el, 2),
            "expected_loss_pct_of_principal": round(el / principal * 100, 2) if principal else 0.0}


def scenarios(settlements: list[float], principal: float, apr_pct: float, flex_pct: float,
              floor: float = DEFAULT_FLOOR, cap: float = DEFAULT_CAP) -> list[dict[str, Any]]:
    """Slow (sales 20% lower), expected, and worst case (nothing repaid by day 180, all converted to a fixed EDI)."""
    slow = plan([c * STRESS_HAIRCUT for c in settlements], principal, apr_pct, flex_pct, floor, cap)
    exp = plan(settlements, principal, apr_pct, flex_pct, floor, cap)
    worst_res = total_repayable(principal, apr_pct, MAX_TENURE_DAYS)
    worst_ci = round(worst_res * apr_pct / 100 * CONVERT_DAYS / 365, 2)
    out = []
    for name, days, interest in (("slow (sales 20% lower)", slow["expected_days"], slow["interest"]),
                                 ("expected", exp["expected_days"], exp["interest"]),
                                 (f"worst case ({MAX_TENURE_DAYS}+{CONVERT_DAYS} days, nothing repaid by day {MAX_TENURE_DAYS})",
                                  MAX_TENURE_DAYS + CONVERT_DAYS, round(worst_res - principal + worst_ci, 2))):
        out.append({"scenario": name, "days": days, "interest_inr": interest, "total_inr": round(principal + interest, 2)})
    return out


def weekly_schedule(settlements: list[float], total: float, flex_pct: float, floor: float, cap: float,
                    conversion: dict | None) -> list[dict[str, Any]]:
    """Indicative repayment schedule (by week) from the expected replay; plus the conversion phase if any."""
    r = _replay_flex([float(c) for c in settlements] or [0.0], total - (conversion or {}).get("interest_inr", 0.0),
                     flex_pct, floor, cap, record=True)
    out, bal = [], total
    for w in range(0, len(r["deductions"]), 7):
        paid = sum(r["deductions"][w:w + 7])
        bal -= paid
        out.append({"week": w // 7 + 1, "days": f"{w + 1}-{min(w + 7, len(r['deductions']))}",
                    "expected_deduction_inr": round(paid, 2), "balance_after_inr": round(max(bal, 0.0), 2)})
    if conversion:
        out.append({"week": len(out) + 1, "days": f"{MAX_TENURE_DAYS + 1}-{MAX_TENURE_DAYS + CONVERT_DAYS}",
                    "expected_deduction_inr": round(conversion["edi_inr"] * CONVERT_DAYS, 2), "balance_after_inr": 0.0,
                    "note": f"fixed EDI ₹{conversion['edi_inr']:,.2f}/day (backup mandate)"})
    return out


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
         "detail": (f"Normally {flex_pct:g}%. On a slow day where {flex_pct:g}% is below the ₹{floor:,.0f} carry trigger we take only "
                    f"{flex_pct:g}% and carry the gap forward with no penalty; it is caught up on good days, never above "
                    f"{share:g}% of that day's sales."),
         "proof": (f"Highest share of a day's sales taken: {r['max_share_pct']:.1f}% · carried forward in the 30-day back-test "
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
    # symmetry with Flex: interest runs for the Fixed loan's actual days (bounced instalments delay repayment)
    fixed_interest = round(total_repayable(principal, apr_pct, fx["days"]) - principal, 2)
    fixed_total = round(principal + fixed_interest + fixed_charges, 2)
    fxb = _replay_fixed(hist, edi, tenure_days, buffer=edi)
    fxb_interest = round(total_repayable(principal, apr_pct, fxb["days"]) - principal, 2)
    fxb_total = round(principal + fxb_interest + fxb["bounces"] * BOUNCE_CHARGE, 2)
    window_all = [c for c in hist[-BACKTEST_DAYS:] if c > 0]
    need = round(STRESS_NEED_SHARE * sorted(window_all)[len(window_all) // 2], 2) if window_all else 0.0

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
        # identical test for both plans: the day's sales covered the need, but after repayment + charges they don't
        fixed_stress += int(cash >= need > 0 and cash - f_take < need)
        flex_stress += int(cash >= need > 0 and cash - x_ded < need)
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
                + ("Choose a higher % to avoid this." if flex_pct < FLEX_MAX else
                   "15% is the maximum share; a smaller loan amount would avoid this."))
    days_diff = p["expected_days"] - fx["days"]
    interest_diff = round(p["interest"] - fixed_interest, 2)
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
            "basis": "Both plans replay the merchant's same 90-day settlement history from day 1 until repaid; "
                     "interest runs for each plan's actual days.",
            "fixed": {"principal": principal, "interest": fixed_interest,
                      "expected_bounce_charges": fixed_charges, "expected_bounces": fx["bounces"],
                      "total": fixed_total, "days_to_repay": fx["days"], "repaid_in_horizon": fx["repaid"]},
            "flex": {"principal": principal, "interest": p["interest"], "expected_bounce_charges": 0.0,
                     "expected_bounces": 0, "total": flex_total, "days_to_repay": p["expected_days"],
                     "hits_max_tenure": hm},
            "interest_difference_inr": interest_diff,
            "bounce_charges_avoided_inr": fixed_charges,
            "flex_saves_inr": saving,
            "sensitivity_bank_buffer": {
                "buffer_inr": edi, "fixed_bounces": fxb["bounces"], "fixed_days_to_repay": fxb["days"],
                "fixed_total": fxb_total, "flex_saves_inr": round(fxb_total - flex_total, 2),
                "text": f"If the merchant kept 1 EDI (₹{edi:,.0f}) in the bank behind the mandate, Fixed would bounce "
                        f"{fxb['bounces']}× and cost ₹{fxb_total:,.2f}; Flex would then cost ₹{abs(fxb_total - flex_total):,.2f} "
                        f"{'less' if fxb_total >= flex_total else 'more'}."},
            "headline": ((f"Flex interest is ₹{abs(interest_diff):,.2f} {'more' if interest_diff > 0 else 'less'} than Fixed. "
                          if abs(interest_diff) >= 0.01 else "Flex and Fixed interest are the same. ")
                         + f"Its advantage is liquidity and no penalties: ₹{fixed_charges:,.0f} of expected bounce charges "
                         f"avoided (assuming no bank buffer behind the mandate)."),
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
        "calibration": cal,
        "risk": {"out_of_sample": out_of_sample(hist, principal, apr_pct, floor, cap),
                 "expected_loss": expected_loss(hist, principal, apr_pct, flex_pct,
                                                flex_total - (conv or {}).get("interest_inr", 0.0), floor, cap)},
        "scenarios": scenarios(hist, principal, apr_pct, flex_pct, floor, cap),
        "schedule": weekly_schedule(hist, flex_total, flex_pct, floor, cap, conv),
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
            "stress_need_inr": need,
            "stress_day_definition": (f"Repayment-induced stress day (same test for both plans): the day's sales covered the "
                                      f"merchant's working-capital need (₹{need:,.0f} = {int(STRESS_NEED_SHARE * 100)}% of their "
                                      f"own median daily settlement), but the cash left after repayment and charges did not. "
                                      f"Flex can fail this test too; its share is capped at {max_share_pct(flex_pct):g}% of sales."),
        },
    }
