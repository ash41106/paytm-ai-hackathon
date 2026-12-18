"""RBI Digital Lending Directions 2025: a neutral multi-lender offer menu and the Key Fact Statement (KFS).

Paytm acts only as the LSP (Lending Service Provider). Every loan is booked by a regulated NBFC,
disbursed straight to the borrower's bank account and repaid straight to the lender.
All lender terms below are simulated for the demo.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable, Optional

from flex_edi_engine import total_repayable

LENDERS: list[dict[str, Any]] = [
    {"id": "hero_fincorp", "name": "Hero FinCorp Ltd.", "regn": "RBI NBFC-ICC (simulated) N-14.03268",
     "min_score": 720, "apr_adj": -2.0, "limit_factor": 1.0, "fee_pct": 1.5, "disbursal": "Within 4 hours",
     "seasonal_tolerant": False, "highlight": "Lowest APR",
     "gro": {"name": "Mr. R. Iyer (Simulated)", "email": "gro@herofincorp.example", "phone": "1800-102-4145"}},
    {"id": "aditya_birla", "name": "Aditya Birla Finance Ltd.", "regn": "RBI NBFC-ICC (simulated) B-13.01271",
     "min_score": 660, "apr_adj": 0.0, "limit_factor": 1.0, "fee_pct": 2.0, "disbursal": "Instant (< 10 min)",
     "seasonal_tolerant": False, "highlight": "Balanced APR · Instant Disbursal",
     "gro": {"name": "Ms. S. Kulkarni (Simulated)", "email": "gro@adityabirla.example", "phone": "1800-270-7000"}},
    {"id": "smfg_india", "name": "SMFG India Credit Co. Ltd.", "regn": "RBI NBFC-ICC (simulated) N-07.00791",
     "min_score": 620, "apr_adj": 1.5, "limit_factor": 1.1, "fee_pct": 2.25, "disbursal": "Same day",
     "seasonal_tolerant": True, "highlight": "Seasonal-Merchant Friendly",
     "gro": {"name": "Mr. A. Nair (Simulated)", "email": "gro@smfgindia.example", "phone": "1800-102-5555"}},
]

DEFAULT_TENURE = 90


def offer_menu(score: int, limit: int, base_apr: float, volatility: float, fraud_flagged: bool,
               decline_title: str | None = None,
               plan_for: Optional[Callable[[float, float], dict]] = None,
               under_review: bool = False) -> list[dict[str, Any]]:
    """`plan_for(principal, apr)` is the Flex-EDI engine plan (flex_edi_engine.plan) at the calibrated default %;
    the card's tenure and interest come from it, so they match the KFS and the simulator exactly."""
    seasonal = volatility > 0.6
    out = []
    for L in LENDERS:
        min_score = L["min_score"] - (40 if (L["seasonal_tolerant"] and seasonal) else 0)
        eligible = (not fraud_flagged) and (not under_review) and limit > 0 and score >= min_score
        factor = L["limit_factor"] * (1.1 if (L["seasonal_tolerant"] and seasonal) else 1.0)
        principal = int(round(limit * factor / 5000) * 5000) if eligible else 0
        apr = round(base_apr + L["apr_adj"], 2)
        fee = round(principal * L["fee_pct"] / 100 * 1.18, 2)
        pl = plan_for(principal, apr) if (plan_for and principal) else None
        days = pl["expected_days"] if pl else DEFAULT_TENURE
        interest = pl["interest"] if pl else round(total_repayable(principal, apr, days) - principal, 2)
        out.append({
            "lender_id": L["id"], "lender_name": L["name"], "highlight": L["highlight"],
            "eligible": eligible, "min_score": min_score, "principal": principal, "apr_pct": apr,
            "processing_fee_pct": L["fee_pct"], "processing_fee_inr": fee, "total_interest_inr": interest,
            "tenure_days": days, "disbursal_tat": L["disbursal"],
            "ineligible_reason": None if eligible else (
                "Circular-trading risk flag" if fraud_flagged
                else "Under manual risk review" if under_review
                else f"Score {score} below lender cut-off {min_score}" if score < min_score
                else (decline_title or "No limit available")),
        })
    # neutral display: sorted by APR, with no paid ranking (RBI DLD 2025, para on LSP neutrality)
    return sorted(out, key=lambda o: (not o["eligible"], o["apr_pct"]))


def build_kfs(persona: dict, offer: dict, sim: dict, decision_id: str) -> dict[str, Any]:
    """KFS for one lender offer. `sim` is flex_edi_engine.simulate() for this offer's principal and APR: the tenure,
    interest, total payable, max-tenure conversion and Trust Charter are all taken from it (one source of truth)."""
    L = next(l for l in LENDERS if l["id"] == offer["lender_id"])
    principal = offer["principal"]
    fee = offer["processing_fee_inr"]
    inp, ten, mt = sim["inputs"], sim["tenure"], sim["max_tenure"]
    flex_pct, floor, cap = inp["flex_pct"], inp["floor"], inp["cap"]
    expected_days, max_days = ten["expected_days"], ten["max_days"]
    interest = ten["expected_interest_inr"]
    today = date.today()
    # APR including fees, the all-in annualised cost the RBI requires (simple-interest approximation)
    all_in_apr = round((interest + fee) / max(principal, 1) * 365 / expected_days * 100, 2) if principal else 0
    return {
        "kfs_id": f"KFS-{offer['lender_id'].upper()[:4]}-{decision_id[-8:]}",
        "generated_on": today.isoformat(),
        "regulatory_basis": "RBI (Digital Lending) Directions, 2025 · KFS format per RBI circular on Key Facts Statement",
        "lender": {"name": L["name"], "registration": L["regn"], "type": "Regulated Entity (NBFC)"},
        "lsp": {"name": "Paytm (One97 Communications Ltd.) — Lending Service Provider",
                "role": "Sourcing, underwriting analytics & collections servicing on behalf of the RE. Paytm does not lend."},
        "borrower": {"name": persona["name"], "business": persona.get("business"), "upi": persona["upi_masked"]},
        "loan": {
            "type": "Working Capital Term Loan with Flex-EDI (revenue-linked repayment)",
            "principal_inr": principal,
            "nominal_interest_rate_pct": offer["apr_pct"],
            "annual_percentage_rate_pct": all_in_apr,
            "tenure_days": expected_days,
            "expected_tenure_days": expected_days,
            "max_tenure_days": max_days,
            "tenure_note": ten["note"],
            "hits_max_tenure": ten["hits_max_tenure"],
            "max_tenure_conversion": mt,
            "processing_fee_inr": fee,
            "processing_fee_note": f"{offer['processing_fee_pct']}% + 18% GST, deducted upfront",
            "total_interest_inr": interest,
            "total_amount_payable_inr": ten["expected_total_repayable"],
            "cost_vs_fixed_edi": sim["cost_comparison"],
            "scenarios": [{**sc, "apr_all_in_pct": round((sc["interest_inr"] + fee) / max(principal, 1) * 365 / sc["days"] * 100, 2)}
                          for sc in sim["scenarios"]],
            "scenario_note": "The cost of a Flex-EDI loan depends on your future sales. APR and total payable are shown for a "
                             "slow case (sales 20% lower), the expected case and the worst case (nothing repaid by day "
                             f"{max_days}, the balance then converted to a fixed EDI).",
            "net_disbursed_inr": round(principal - fee, 2),
        },
        "repayment": {
            "mode": "Flex-EDI: a % of the daily Soundbox UPI settlement (pay-as-you-earn)",
            "flex_edi_pct": flex_pct, "carry_trigger_inr": floor, "daily_cap_inr": cap,
            "no_sales_day": "No deduction on a day with zero settlement",
            "max_share_of_daily_sales_pct": sim["max_share_pct"],
            "slow_day_rule": (f"If {flex_pct:g}% of a day's sales is below the ₹{floor:g} floor, only {flex_pct:g}% is taken; "
                              f"the gap is carried forward with no penalty and caught up on good days, never above "
                              f"{sim['max_share_pct']:g}% of that day's sales or the ₹{cap:g} daily cap."),
            "carry_forward_clause": (f"Daily deduction D = min(cap, s × p) where s is that payout batch's net settlement "
                                     f"(after refunds and chargebacks) and p = {flex_pct:g}%. If s × p < ₹{floor:g} "
                                     f"(the carry trigger), the gap ₹{floor:g} − s × p is added to a carry-forward balance C "
                                     f"(no interest, no penalty). On a batch where s × p ≥ ₹{floor:g}, D = min(cap, "
                                     f"s × {sim['max_share_pct']:g}%, s × p + C) and C falls by the extra collected. "
                                     f"No settlement, no deduction."),
            "settlement_basis": "Deducted from each T+1 payout batch of your Soundbox settlement, credited to the lender's "
                                "account (no LSP pool account). Weekend/holiday sales settle in the next business-day batch.",
            "backup_mandate": (f"A backup UPI-Autopay mandate (max ₹{cap:g}/day) is registered at sanction and used ONLY in "
                               f"the fixed-EDI conversion after day {max_days}, or after 7 payout batches in a row with ₹0 "
                               f"collected (you are notified first). It is never used while Flex deductions run normally."),
            "avg_daily_deduction_inr": sim["avg_flex_deduction"],
            "fixed_edi_equivalent_inr": sim["fixed_edi"],
            "prepayment": "Allowed at any time; no foreclosure charge",
        },
        "charges": {
            "penal_charges": "None on Flex-EDI. Fixed-EDI dishonour, if opted: ₹200 + 18% GST = ₹236 (not capitalised)",
            "other_charges": "None. No charge exists that is not listed in this KFS (RBI DLD 2025).",
        },
        "cooling_off": {
            "period_days": 3,
            "text": "You can exit the loan within 3 days of disbursal by repaying the principal and pro-rata APR. "
                    "No penalty and no processing-fee retention beyond the actual cost (look-up period).",
        },
        "disbursal": {"direct_bank_to_bank": True,
                      "text": "Funds go directly from the lender's account to the borrower's bank account. No pass-through or pool account of the LSP."},
        "grievance_redressal": {
            "nodal_officer_lender": L["gro"],
            "nodal_officer_lsp": {"name": "Paytm Lending GRO (Simulated)", "email": "lending.gro@paytm.example", "phone": "0120-4456456"},
            "escalation": "If unresolved in 30 days: RBI Integrated Ombudsman Scheme — cms.rbi.org.in",
        },
        "trust_charter": sim["trust_charter"],
        "repayment_schedule_annex": {"basis": "Indicative, by week, from replaying your own 90-day settlement history; "
                                              "actual deductions follow your actual sales.",
                                     "weeks": sim["schedule"]},
        "data_privacy": "Data is used only for the consented purpose (CREDIT_UW_90D) under the DPDP Act 2023. You can revoke consent at any time in the app.",
        "first_due_date": (today + timedelta(days=1)).isoformat(),
    }
