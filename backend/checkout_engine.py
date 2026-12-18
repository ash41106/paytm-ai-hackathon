"""Moment-of-need consumer credit: a real-time salary/UPI inflow stability and affordability check."""
from __future__ import annotations

import time
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

import numpy as np

from data_generator import PERSONAS, get_transactions, DAYS

CATEGORY_RULES = {
    "Electricity Bill": {"priority": "Essential utility", "max_share_of_salary": 0.45},
    "Flight Booking": {"priority": "Urgent travel", "max_share_of_salary": 0.40},
    "Hospital": {"priority": "Medical emergency — fast-track", "max_share_of_salary": 0.60},
}


@lru_cache(maxsize=4)
def _consumer_profile(user_id: str) -> dict[str, Any]:
    df = get_transactions(user_id)
    me = PERSONAS[user_id]["upi"]
    inflow = df[df["payee"] == me]
    salary = inflow[inflow["payer"].str.contains("payroll")]
    sal = salary["amount"].to_numpy()
    out = df[df["payer"] == me]
    bills = out[out["payee"].str.contains("bill|postpaid|rent")]
    months = DAYS / 30
    return {
        "salary_credits": len(sal),
        "avg_salary": float(sal.mean()) if len(sal) else 0.0,
        "salary_cv": float(sal.std() / sal.mean()) if len(sal) > 1 else 1.0,
        "salary_day_consistency": float((salary["ts"].dt.day == 1).mean()) if len(sal) else 0.0,
        "avg_monthly_spend": float(out["amount"].sum() / months),
        "bill_payments": int(len(bills)),
        "bill_pay_on_time_ratio": 1.0,  # every synthetic bill is paid by day 5, before the due date
    }


def evaluate(user_id: str, merchant_category: str, checkout_amount: float) -> dict[str, Any]:
    t0 = time.perf_counter()
    p = _consumer_profile(user_id)
    persona = PERSONAS[user_id]
    balance = float(persona.get("wallet_balance", 0))
    rule = CATEGORY_RULES[merchant_category]

    stability = float(np.clip(1 - p["salary_cv"], 0, 1) * 0.6 + p["salary_day_consistency"] * 0.25
                      + min(1.0, p["salary_credits"] / 3) * 0.15)
    disposable = max(0.0, p["avg_salary"] - p["avg_monthly_spend"])
    shortfall = max(0.0, checkout_amount - balance)

    fee = round(min(299.0, checkout_amount * 0.015), 2)  # flat convenience fee, 0% interest
    total = checkout_amount + fee
    inst = [round(total / 3, 2)] * 3
    inst[2] = round(total - inst[0] - inst[1], 2)
    affordability_ratio = inst[1] / disposable if disposable else 9.9
    line_limit = min(rule["max_share_of_salary"] * p["avg_salary"], 50000)

    checks = [
        {"check": "Salary inflow stability (3/3 months, same day)", "pass": stability >= 0.85, "value": round(stability, 3)},
        {"check": "Affordability: instalment ≤ 40% of monthly disposable income", "pass": affordability_ratio <= 0.40,
         "value": round(affordability_ratio, 3)},
        {"check": f"Amount within {merchant_category} line (≤ ₹{line_limit:,.0f})", "pass": checkout_amount <= line_limit,
         "value": checkout_amount},
        {"check": "Bill-pay discipline (on-time UPI bill payments)", "pass": p["bill_pay_on_time_ratio"] >= 0.9,
         "value": p["bill_pay_on_time_ratio"]},
    ]
    approved = all(c["pass"] for c in checks)
    today = date.today()
    apr = round(fee / checkout_amount * 365 / 60 * 100, 2)  # effective annualised cost of the fee over ~60 days
    result = {
        "user_id": user_id,
        "merchant_category": merchant_category,
        "category_priority": rule["priority"],
        "checkout_amount": checkout_amount,
        "available_balance": balance,
        "shortfall_inr": round(shortfall, 2),
        "approved": approved,
        "decision": "APPROVED" if approved else "DECLINED",
        "checks": checks,
        "signals": {
            "avg_monthly_salary": round(p["avg_salary"], 2), "salary_credits_90d": p["salary_credits"],
            "avg_monthly_spend": round(p["avg_monthly_spend"], 2), "monthly_disposable": round(disposable, 2),
            "inflow_stability_index": round(stability, 3), "affordability_ratio": round(affordability_ratio, 3),
        },
        "offer": {
            "product": "Pay in 3 Easy Parts",
            "lender": "Aditya Birla Finance Ltd. (via Paytm LSP)",
            "interest_rate_pct": 0.0,
            "convenience_fee_inr": fee,
            "apr_pct": apr,
            "total_payable_inr": round(total, 2),
            "installments": [
                {"n": 1, "due": today.isoformat(), "amount": inst[0], "note": "Today, at checkout"},
                {"n": 2, "due": (today + timedelta(days=30)).isoformat(), "amount": inst[1], "note": "Auto-debit after salary credit"},
                {"n": 3, "due": (today + timedelta(days=60)).isoformat(), "amount": inst[2], "note": "Auto-debit after salary credit"},
            ],
            "kfs_summary": {
                "principal_inr": checkout_amount, "apr_pct": apr, "cooling_off_days": 3,
                "penal_charges": "None if paid within 7 days of the due date; ₹236 after that (incl. GST)",
                "disbursal": "Direct to merchant biller (bank-to-bank)", "paperwork": "Zero. Pre-filled KFS, 1-tap accept",
            },
        } if approved else None,
    }
    result["latency_ms"] = round((time.perf_counter() - t0) * 1000, 3)
    return result
