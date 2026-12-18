"""30-day side-by-side simulation: traditional Fixed EDI (NACH auto-debit) vs AI Flex-EDI (pay-as-you-earn)."""
from __future__ import annotations

from typing import Any

import numpy as np

BOUNCE_FEE = 200.0
GST = 0.18
BOUNCE_CHARGE = round(BOUNCE_FEE * (1 + GST), 2)  # ₹236
SCORE_HIT_PER_BOUNCE = 12  # bureau-style points lost per dishonour


def total_repayable(principal: float, apr_pct: float, tenure_days: int) -> float:
    return round(principal * (1 + apr_pct / 100 * tenure_days / 365), 2)


def simulate(settlements: list[float], principal: float, apr_pct: float, tenure_days: int = 90,
             flex_pct: float = 8.0, floor: float = 150.0, cap: float = 2000.0) -> dict[str, Any]:
    s = np.asarray(settlements[-30:], dtype=float)
    due = total_repayable(principal, apr_pct, tenure_days)
    edi = round(due / tenure_days, 2)

    fixed_out, flex_out = due, due
    rows = []
    fb = xb = fixed_stress = flex_stress = 0
    fixed_paid = flex_paid = penalties = 0.0
    for d, cash in enumerate(s.tolist(), start=1):
        # Fixed EDI: debit the full EDI if the balance covers it, otherwise it bounces
        if cash >= edi:
            f_ded, f_bounce = edi, False
        else:
            f_ded, f_bounce = 0.0, True
            fb += 1
            penalties += BOUNCE_CHARGE
        f_ded = min(f_ded, fixed_out)
        fixed_out -= f_ded
        fixed_paid += f_ded
        # Flex-EDI: a % of the day's settlement within [floor, cap], never more than the cash that came in
        if cash <= 0:
            x_ded, x_short = 0.0, False  # no sales -> nothing due (revenue share of zero)
        else:
            want = min(cap, max(floor, cash * flex_pct / 100))
            x_ded = min(want, cash)
            x_short = cash < floor
            xb += int(x_short)
        x_ded = min(x_ded, flex_out)
        flex_out -= x_ded
        flex_paid += x_ded
        f_keep = cash - f_ded - (BOUNCE_CHARGE if f_bounce else 0)
        x_keep = cash - x_ded
        # stress day: a bounce, or the repayment plus charges eat more than 30% of the day's sales,
        # leaving too little for stock and wages
        f_take = f_ded + (BOUNCE_CHARGE if f_bounce else 0)
        fixed_stress += int(f_bounce or (cash > 0 and f_take > 0.30 * cash))
        flex_stress += int(x_short or (cash > 0 and x_ded > 0.30 * cash))
        rows.append({"day": d, "settlement": round(float(cash), 2),
                     "fixed_deduction": round(f_ded, 2), "fixed_bounce": f_bounce,
                     "fixed_bounce_marker": round(float(cash), 2) if f_bounce else None,
                     "flex_deduction": round(x_ded, 2), "flex_shortfall": x_short,
                     "fixed_outstanding": round(fixed_out, 2), "flex_outstanding": round(flex_out, 2),
                     "fixed_retained": round(f_keep, 2), "flex_retained": round(x_keep, 2)})

    avg_flex = flex_paid / len(s) if len(s) else 0
    flex_days = int(np.ceil(due / avg_flex)) if avg_flex > 0 else None
    # Fixed EDI: every bounced instalment is pushed to the end of the tenure
    fixed_days = tenure_days + fb
    return {
        "inputs": {"principal": principal, "apr_pct": apr_pct, "tenure_days": tenure_days,
                   "flex_pct": flex_pct, "floor": floor, "cap": cap},
        "total_repayable": due,
        "fixed_edi": edi,
        "avg_flex_deduction": round(avg_flex, 2),
        "daily": rows,
        "summary": {
            "fixed_bounces": fb,
            "flex_bounces": xb,
            "bounce_charge_inr": BOUNCE_CHARGE,
            "penalties_saved_inr": round(penalties, 2),
            "credit_score_hit_avoided_pts": fb * SCORE_HIT_PER_BOUNCE,
            "fixed_paid_30d": round(fixed_paid, 2),
            "flex_paid_30d": round(flex_paid, 2),
            "fixed_days_to_repay": fixed_days,
            "flex_days_to_repay": flex_days,
            "days_to_repay_diff": (flex_days - fixed_days) if flex_days else None,
            "fixed_stress_days": fixed_stress,
            "flex_stress_days": flex_stress,
            "merchant_survival_uplift_pct": round((fixed_stress - flex_stress) / len(s) * 100, 1) if len(s) else 0.0,
        },
    }
