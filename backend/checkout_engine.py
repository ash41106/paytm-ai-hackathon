"""Moment-of-need consumer credit ("Pay in 3" at checkout).

Who: a salaried UPI user whose salary lands in the same account every month.
Moment: a bill payment at checkout that would FAIL because the balance is short.

Only the shortfall moment is financed. The user pays what they can today from their own balance (the day-0 part,
always <= balance), the lender pays the rest to the biller, so the bill is paid in full today. The financed principal
plus a one-time fee is auto-debited in equal parts on the day after the next salary credits. The all-in APR is the
XIRR of that exact dated cash-flow schedule (RBI Digital Lending Directions: APR must include every fee).

Every function that decides is pure (profile, balance, open loans and `today` are inputs) so tests can build other
consumers programmatically. `profile_for()` / `preapproved()` read the persona data and the SQLite loan ledger.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
import uuid
from datetime import date, timedelta
from typing import Any, Optional

import numpy as np
import pandas as pd

from data_generator import DAYS, PERSONAS, bill_ledger, get_transactions, today as app_today

MODEL_VERSION = "checkout-affordability-v2.0"
LENDER = "Aditya Birla Finance Ltd. (simulated NBFC; Paytm acts as LSP)"
GRIEVANCE = "Nodal grievance officer, Aditya Birla Finance (simulated): grievance@abfl.example · 1800-000-000 · RBI CMS if unresolved in 30 days"

CATEGORY_RULES = {
    "Electricity Bill": {"priority": "Essential utility", "max_share_of_salary": 0.45},
    "Flight Booking": {"priority": "Urgent travel", "max_share_of_salary": 0.40},
    "Hospital": {"priority": "Medical emergency, fast-track", "max_share_of_salary": 0.60},
}

LINE_SHARE_OF_SALARY = 0.50   # overall pre-approved line = 50% of monthly salary ...
LINE_CAP_INR = 50_000         # ... capped at ₹50k across ALL open checkout loans
FOIR_MAX = 0.40               # all checkout EMIs together <= 40% of monthly disposable income
STABILITY_MIN = 0.85
ON_TIME_MIN = 0.90
FEE_RATE = 0.015              # one-time processing fee on the financed principal (incl. GST) ...
FEE_CAP_INR = 299.0           # ... capped
DEFAULT_SPLIT = 3             # today + 2 salary-linked auto-debits
MAX_SPLIT = 6
MIN_CREDIT_INR = 500.0
RESERVE_CAP_INR = 500.0       # day-0 never empties the account: keep min(₹500, 20% of balance) until payday
RESERVE_SHARE = 0.20
COOLING_OFF_DAYS = 3
PENAL_CHARGE_INR = 236.0      # flat, per overdue instalment, incl. GST; no penal interest, no compounding


# ---------------- maths ----------------
def xirr(flows: list[tuple[date, float]]) -> float:
    """Annual effective rate r with sum(cf / (1+r)^(days/365)) = 0 (Excel XIRR convention). Bisection: robust."""
    t0 = min(d for d, _ in flows)

    def npv(r: float) -> float:
        return sum(cf / (1 + r) ** ((d - t0).days / 365) for d, cf in flows)

    lo, hi = -0.99, 100.0
    f_lo = npv(lo)
    if f_lo * npv(hi) > 0:
        raise ValueError("XIRR has no root in (-99%, 10000%)")
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if abs(f_mid) < 1e-9:
            break
        if (f_mid > 0) == (f_lo > 0):
            lo, f_lo = mid, f_mid
        else:
            hi = mid
    return (lo + hi) / 2


def debit_dates(today: date, salary_day: int, n: int) -> list[date]:
    """n auto-debit dates: the day after each of the next n salary credits (strictly after today)."""
    y, m = today.year, today.month
    out: list[date] = []
    while len(out) < n:
        d = date(y, m, min(salary_day, 28)) + timedelta(days=1)
        if d > today:
            out.append(d)
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


# ---------------- profile ----------------
def build_profile(df: pd.DataFrame, upi: str, bills: pd.DataFrame, days: int = DAYS) -> dict[str, Any]:
    """Pure: behavioural profile from UPI transactions and the bill ledger (due date vs paid date)."""
    inflow = df[df["payee"] == upi]
    salary = inflow[inflow["payer"].str.contains("payroll")]
    salary_source = "payer handle contains 'payroll'"
    if salary.empty and len(inflow):
        # fallback: the largest recurring monthly credit from one payer (>= 2 months, >= ₹10k, amount CV < 15%)
        g = inflow[inflow["amount"] >= 10000].groupby("payer")
        cands = [(payer, x) for payer, x in g if x["ts"].dt.to_period("M").nunique() >= 2
                 and x["amount"].std(ddof=0) / x["amount"].mean() < 0.15]
        if cands:
            payer, salary = max(cands, key=lambda t: t[1]["amount"].sum())
            salary_source = f"recurring monthly credit from one payer ({len(salary)} credits); production: AA statement / employer list"
        else:
            salary_source = "no salary pattern found (production: AA bank-statement classifier)"
    sal = salary["amount"].to_numpy(dtype=float)
    out = df[df["payer"] == upi]
    sal_days = salary["ts"].dt.day
    salary_day = int(sal_days.mode().iloc[0]) if len(sal) else 1
    on_time = int((bills["paid_date"] <= bills["due_date"]).sum()) if len(bills) else 0
    months = days / 30
    return {
        "salary_source": salary_source,
        "salary_credits": int(len(sal)),
        "expected_salary_credits": int(round(months)),
        "avg_salary": float(sal.mean()) if len(sal) else 0.0,
        "salary_cv": float(sal.std() / sal.mean()) if len(sal) > 1 and sal.mean() else 1.0,
        "salary_day": salary_day,
        "salary_day_consistency": float((sal_days == salary_day).mean()) if len(sal) else 0.0,
        "avg_monthly_spend": float(out["amount"].sum() / months),
        "bills_total": int(len(bills)),
        "bills_on_time": on_time,
        "bill_pay_on_time_ratio": on_time / len(bills) if len(bills) else 0.0,
    }


def profile_for(user_id: str) -> dict[str, Any]:
    persona = PERSONAS[user_id]
    if persona.get("type") != "consumer":
        raise KeyError(user_id)
    return build_profile(get_transactions(user_id), persona["upi"], bill_ledger(user_id))


def stability_index(p: dict[str, Any]) -> float:
    cover = min(1.0, p["salary_credits"] / max(1, p["expected_salary_credits"]))
    return float(np.clip(1 - p["salary_cv"], 0, 1) * 0.6 + p["salary_day_consistency"] * 0.25 + cover * 0.15)


def credit_line(p: dict[str, Any]) -> float:
    return float(min(LINE_SHARE_OF_SALARY * p["avg_salary"], LINE_CAP_INR))


def outstanding_principal(loan: dict[str, Any], today: date) -> tuple[float, float]:
    """(principal still outstanding, monthly EMI still running) as of `today`, amortising by the dated schedule.
    Each instalment after day 0 repays principal and fee pro rata. Assumption: past-due instalments are treated as paid
    (no lender repayment feed in the demo), so a missed EMI would free line it should not; roadmap: the lender feed."""
    later = loan["schedule"][1:]
    total = sum(i["amount"] for i in later) or 1.0
    share = loan["principal_inr"] / total
    paid = sum(i["amount"] for i in later if date.fromisoformat(i["due"]) <= today)
    remaining = [i for i in later if date.fromisoformat(i["due"]) > today]
    return max(0.0, loan["principal_inr"] - paid * share), (loan["monthly_emi_inr"] if remaining else 0.0)


def exposure(open_loans: list[dict[str, Any]], today: Optional[date] = None) -> dict[str, float]:
    today = today or app_today()
    amort = [outstanding_principal(l, today) for l in open_loans]
    live = [a for a in amort if a[0] > 0.005 or a[1] > 0]
    return {"open_loans": len(live),
            "outstanding_principal_inr": round(sum(a[0] for a in amort), 2),
            "existing_monthly_emi_inr": round(sum(a[1] for a in amort), 2),
            "upfront_paid_inr": round(sum(l["upfront_inr"] for l in open_loans), 2)}


def reserve_for(balance: float) -> float:
    return round(min(RESERVE_CAP_INR, RESERVE_SHARE * balance), 2)


def available_balance(wallet_balance: float, open_loans: list[dict[str, Any]]) -> float:
    """Balance after the day-0 parts already paid from it for open checkout loans."""
    return round(max(0.0, wallet_balance - exposure(open_loans)["upfront_paid_inr"]), 2)


# ---------------- offer ----------------
def build_offer(amount: float, balance: float, n: int, today: date, salary_day: int) -> dict[str, Any]:
    reserve = reserve_for(balance)                        # liquidity floor left in the account until payday
    upfront = round(max(0.0, min(amount / n, balance - reserve)), 2)  # day-0 part: ≤ balance − reserve
    principal = round(amount - upfront, 2)                # lender pays this to the biller today
    fee = round(min(FEE_CAP_INR, principal * FEE_RATE), 2)
    repay = round(principal + fee, 2)
    k = n - 1
    parts = [round(repay / k, 2)] * k
    parts[-1] = round(repay - sum(parts[:-1]), 2)
    dates = debit_dates(today, salary_day, k)
    flows = [(today, -amount), (today, upfront)] + list(zip(dates, parts))  # bill value received vs everything paid
    apr = round(xirr(flows) * 100, 2)
    inst = [{"n": 1, "due": today.isoformat(), "amount": upfront, "note": "Today, from your balance"}] + [
        {"n": i + 2, "due": d.isoformat(), "amount": a, "note": "Auto-debit the day after salary credit"}
        for i, (d, a) in enumerate(zip(dates, parts))]
    cooling = (today + timedelta(days=COOLING_OFF_DAYS)).isoformat()
    offer = {
        "product": f"Pay in {n}",
        "n_instalments": n,
        "lender": LENDER,
        "bill_amount_inr": amount,
        "upfront_today_inr": upfront,
        "balance_left_after_today_inr": round(balance - upfront, 2),
        "credit_amount_inr": principal,
        "processing_fee_inr": fee,
        "interest_inr": 0.0,
        "apr_pct": apr,
        "total_payable_inr": round(upfront + repay, 2),
        "total_cost_of_credit_inr": fee,
        "monthly_emi_inr": max(parts),
        "headline": f"₹{fee:,.2f} fee · all-in APR {apr}%",
        "installments": inst,
        "cash_flows": [{"date": d.isoformat(), "amount": round(cf, 2)} for d, cf in flows],
        "kfs_summary": {
            "lender": LENDER,
            "credit_amount_inr": principal,
            "paid_from_your_balance_today_inr": upfront,
            "balance_kept_for_you_inr": round(balance - upfront, 2),
            "processing_fee_inr": fee,
            "interest_inr": 0.0,
            "all_in_apr_pct": apr,
            "apr_basis": "XIRR of the dated schedule, includes the processing fee (RBI Digital Lending Directions)",
            "total_cost_of_credit_inr": fee,
            "repayment_schedule": "; ".join(f"{i['due']}: ₹{i['amount']:,.2f}" for i in inst),
            "penal_charges": f"₹{PENAL_CHARGE_INR:.0f} flat per overdue instalment (incl. GST), only after 7 days past due; no penal interest",
            "cooling_off": f"{COOLING_OFF_DAYS} days (until {cooling}): exit by repaying the principal, no fee charged",
            "disbursal": "Direct to the biller (lender account to biller account); never via a third-party pool",
            "disbursal_basis": ("The lender pays the financed amount straight to the biller's settlement account over the "
                                "payment-aggregator rail as payment of THIS bill (the borrower authorises it at checkout); "
                                "the money never reaches the borrower or a Paytm pool account (RBI DLD 2025)."),
            "mandate": (f"UPI-Autopay mandate registered at checkout (UPI PIN), max ₹{max(parts):,.2f} per debit, only on the "
                        f"scheduled dates; revocable after the loan closes. If the mandate fails, no loan is created."),
            "cic_reporting": "The lender reports this loan to all four credit bureaus (CICs) monthly.",
            "grievance": GRIEVANCE,
        },
    }
    # the KFS the borrower sees is bound by hash: accept must present it, any change in terms gives 409 KFS_CHANGED
    offer["kfs_sha256"] = hashlib.sha256(json.dumps(offer, sort_keys=True, default=str).encode()).hexdigest()
    return offer


# ---------------- decision ----------------
def evaluate_profile(p: dict[str, Any], balance: float, category: str, amount: float,
                     open_loans: list[dict[str, Any]], today: date, n: int = DEFAULT_SPLIT,
                     _counter: bool = True, bureau: dict | None = None) -> dict[str, Any]:
    """Pure decision for any consumer profile. `balance` is the balance available right now.
    `bureau`: the CIC pull (a stub in the demo): its existing EMIs count towards FOIR."""
    import bureau_stub
    bureau = bureau if bureau is not None else bureau_stub.bureau_pull("consumer")
    rule = CATEGORY_RULES[category]
    ex = exposure(open_loans, today)
    stability = stability_index(p)
    disposable = max(0.0, p["avg_salary"] - p["avg_monthly_spend"])
    line = credit_line(p)
    line_available = max(0.0, line - ex["outstanding_principal_inr"])
    shortfall = round(max(0.0, amount - balance), 2)
    base = {
        "merchant_category": category, "category_priority": rule["priority"], "checkout_amount": amount,
        "available_balance": balance, "shortfall_inr": shortfall,
        "moment": {"user_segment": "Salaried UPI user", "trigger": "Shortfall detected at checkout",
                   "shortfall_inr": shortfall, "pre_approved_line_inr": round(line, 2),
                   "line_available_inr": round(line_available, 2)},
        "exposure": {**ex, "credit_line_inr": round(line, 2), "line_available_inr": round(line_available, 2)},
    }
    if amount <= balance:
        return {**base, "approved": False, "decision": "NOT_NEEDED", "checks": [], "reasons": [],
                "signals": {}, "offer": None, "counter_offer": None, "max_eligible_inr": 0.0,
                "message": "Your balance covers this payment. No credit is offered and no fee is charged."}

    offer = build_offer(amount, balance, n, today, p["salary_day"])
    principal = offer["credit_amount_inr"]
    cat_line = rule["max_share_of_salary"] * p["avg_salary"]
    bureau_emi = float(bureau.get("existing_emi_inr") or 0.0)
    total_emi = ex["existing_monthly_emi_inr"] + bureau_emi + offer["monthly_emi_inr"]
    foir = total_emi / disposable if disposable else 9.9
    checks = [
        {"id": "salary_stability", "check": f"Salary inflow stability ({p['salary_credits']}/{p['expected_salary_credits']} credits, "
         f"{p['salary_day_consistency']:.0%} on day {p['salary_day']})", "pass": stability >= STABILITY_MIN,
         "value": round(stability, 3), "threshold": STABILITY_MIN,
         "reason": "Salary credits are irregular in the last 90 days", "hard": True},
        {"id": "bill_discipline", "check": f"Bill-pay discipline ({p['bills_on_time']}/{p['bills_total']} bills paid by the due date)",
         "pass": p["bill_pay_on_time_ratio"] >= ON_TIME_MIN, "value": round(p["bill_pay_on_time_ratio"], 3),
         "threshold": ON_TIME_MIN, "reason": "Too many recurring bills were paid after their due date", "hard": True},
        {"id": "category_line", "check": f"Credit within the {category} limit (≤ ₹{cat_line:,.0f})", "pass": principal <= cat_line,
         "value": principal, "threshold": round(cat_line, 2), "reason": f"₹{principal:,.0f} is above the {category} limit", "hard": False},
        {"id": "exposure_cap", "check": f"Within the pre-approved line (₹{line_available:,.0f} of ₹{line:,.0f} free)",
         "pass": principal <= line_available, "value": principal, "threshold": round(line_available, 2),
         "reason": f"Open checkout loans already use ₹{ex['outstanding_principal_inr']:,.0f} of the ₹{line:,.0f} line", "hard": False},
        {"id": "foir", "check": f"Affordability: all EMIs ≤ {FOIR_MAX:.0%} of monthly disposable income (incl. bureau "
         f"obligations ₹{bureau_emi:,.0f}{'' if bureau.get('available') else ': bureau not available in demo (stub)'})",
         "pass": foir <= FOIR_MAX,
         "value": round(foir, 3), "threshold": FOIR_MAX,
         "reason": f"EMIs of ₹{total_emi:,.0f}/month would exceed {FOIR_MAX:.0%} of disposable income ₹{disposable:,.0f}", "hard": False},
    ]
    approved = all(c["pass"] for c in checks)
    afford_principal = max(0.0, (FOIR_MAX * disposable - ex["existing_monthly_emi_inr"]) * (MAX_SPLIT - 1) / (1 + FEE_RATE))
    max_eligible = 0.0 if any(c["hard"] and not c["pass"] for c in checks) else \
        float(math.floor(max(0.0, min(line_available, cat_line, afford_principal)) / 100) * 100)
    res = {**base, "approved": approved, "decision": "APPROVED" if approved else "DECLINED", "checks": checks,
           "reasons": [c["reason"] for c in checks if not c["pass"]],
           "signals": {"avg_monthly_salary": round(p["avg_salary"], 2), "salary_credits_90d": p["salary_credits"],
                       "salary_day": p["salary_day"], "avg_monthly_spend": round(p["avg_monthly_spend"], 2),
                       "monthly_disposable": round(disposable, 2), "existing_monthly_emi": ex["existing_monthly_emi_inr"],
                       "inflow_stability_index": round(stability, 3), "affordability_ratio": round(foir, 3),
                       "bill_pay_on_time_ratio": round(p["bill_pay_on_time_ratio"], 3)},
           "offer": offer if approved else None, "counter_offer": None, "max_eligible_inr": max_eligible,
           "message": None}
    if not approved and _counter:
        res["counter_offer"] = _counter_offer(p, balance, category, amount, open_loans, today, n, checks, max_eligible)
    return res


def _counter_offer(p, balance, category, amount, open_loans, today, n, checks, max_eligible) -> Optional[dict[str, Any]]:
    failed = {c["id"] for c in checks if not c["pass"]}
    if failed & {"salary_stability", "bill_discipline"}:
        return None  # behavioural checks: no product fixes these; the 90-day re-review path applies
    for m in range(n + 1, MAX_SPLIT + 1):  # longer split, same bill paid in full today
        alt = evaluate_profile(p, balance, category, amount, open_loans, today, m, _counter=False)
        if alt["approved"]:
            return {"type": "LONGER_SPLIT", "n_instalments": m, "offer": alt["offer"],
                    "message": f"Split into {m} parts instead: ₹{alt['offer']['monthly_emi_inr']:,.0f}/month keeps you within limits"}
    if max_eligible >= MIN_CREDIT_INR:
        rest = round(amount - balance - max_eligible, 2)
        return {"type": "SMALLER_AMOUNT", "n_instalments": MAX_SPLIT, "max_credit_inr": max_eligible, "offer": None,
                "message": f"We can cover up to ₹{max_eligible:,.0f} now; pay the remaining ₹{max(rest, 0):,.0f} with another method"}
    return None


# ---------------- persona-backed entry points ----------------
def pre_approved(user_id: str, open_loans: list[dict[str, Any]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    p = profile_for(user_id)
    line = credit_line(p)
    ex = exposure(open_loans)
    ok = stability_index(p) >= STABILITY_MIN and p["bill_pay_on_time_ratio"] >= ON_TIME_MIN
    nxt = debit_dates(app_today(), p["salary_day"], 1)[0] - timedelta(days=1)
    return {
        "user_id": user_id, "segment": "Salaried UPI user", "name": PERSONAS[user_id]["name"],
        "available_balance": available_balance(float(PERSONAS[user_id].get("wallet_balance", 0)), open_loans),
        "pre_approved": ok, "credit_line_inr": round(line, 2) if ok else 0.0,
        "line_available_inr": round(max(0.0, line - ex["outstanding_principal_inr"]), 2) if ok else 0.0,
        "exposure": ex, "next_salary_date": nxt.isoformat(), "avg_monthly_salary": round(p["avg_salary"], 2),
        "bill_pay_on_time_ratio": round(p["bill_pay_on_time_ratio"], 3),
        "open_loans": [{k: l[k] for k in ("loan_id", "merchant_category", "principal_inr", "monthly_emi_inr",
                                          "n_instalments", "cooling_off_ends", "created_at")} for l in open_loans],
        "latency_ms": round((time.perf_counter() - t0) * 1000, 3),
    }


def evaluate(user_id: str, category: str, amount: float, open_loans: list[dict[str, Any]],
             n: int = DEFAULT_SPLIT, today: Optional[date] = None) -> dict[str, Any]:
    """Full decision from persona data. latency_ms covers the cold path: the profile is rebuilt on every call
    (only the seeded 90-day transaction table is cached, as it would be a feature-store read in production)."""
    t0 = time.perf_counter()
    p = profile_for(user_id)
    bal = available_balance(float(PERSONAS[user_id].get("wallet_balance", 0)), open_loans)
    res = {"user_id": user_id, **evaluate_profile(p, bal, category, amount, open_loans, today or app_today(), n)}
    res["model_version"] = MODEL_VERSION
    res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 3)
    return res


def new_loan_record(res: dict[str, Any], offer: dict[str, Any], consent_hash: str, idem: Optional[str]) -> dict[str, Any]:
    today = date.fromisoformat(offer["installments"][0]["due"])
    return {
        "loan_id": f"CHK-{today.strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}",
        "merchant_category": res["merchant_category"], "bill_amount_inr": res["checkout_amount"],
        "upfront_inr": offer["upfront_today_inr"], "principal_inr": offer["credit_amount_inr"],
        "fee_inr": offer["processing_fee_inr"], "apr_pct": offer["apr_pct"], "monthly_emi_inr": offer["monthly_emi_inr"],
        "n_instalments": offer["n_instalments"], "schedule": offer["installments"], "idempotency_key": idem,
        "consent_hash": consent_hash, "cooling_off_ends": (today + timedelta(days=COOLING_OFF_DAYS)).isoformat(),
        "kfs_sha256": offer.get("kfs_sha256"),
    }
