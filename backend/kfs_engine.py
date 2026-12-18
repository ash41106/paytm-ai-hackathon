"""RBI Digital Lending Directions 2025: a neutral multi-lender offer menu and the Key Fact Statement (KFS).

Paytm acts only as the LSP (Lending Service Provider). Every loan is booked by a regulated NBFC,
disbursed straight to the borrower's bank account and repaid straight to the lender.
All lender terms below are simulated for the demo.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date, timedelta
from typing import Any, Callable, Optional

from data_generator import today as app_today
from flex_edi_engine import total_repayable

LENDERS: list[dict[str, Any]] = [
    {"id": "hero_fincorp", "name": "Hero FinCorp Ltd.", "regn": "RBI NBFC-ICC (simulated) N-14.03268",
     "min_score": 720, "apr_adj": -2.0, "fee_pct": 1.5, "disbursal": "Within 4 hours",
     "seasonal_tolerant": False, "disbursal_rank": 3,
     "gro": {"name": "Mr. R. Iyer (Simulated)", "email": "gro@herofincorp.example", "phone": "1800-102-4145"}},
    {"id": "aditya_birla", "name": "Aditya Birla Finance Ltd.", "regn": "RBI NBFC-ICC (simulated) B-13.01271",
     "min_score": 660, "apr_adj": 0.0, "fee_pct": 2.0, "disbursal": "Instant (< 10 min)",
     "seasonal_tolerant": False, "disbursal_rank": 1,
     "gro": {"name": "Ms. S. Kulkarni (Simulated)", "email": "gro@adityabirla.example", "phone": "1800-270-7000"}},
    {"id": "smfg_india", "name": "SMFG India Credit Co. Ltd.", "regn": "RBI NBFC-ICC (simulated) N-07.00791",
     "min_score": 620, "apr_adj": 1.5, "fee_pct": 2.25, "disbursal": "Same day",
     "seasonal_tolerant": True, "disbursal_rank": 2,
     "gro": {"name": "Mr. A. Nair (Simulated)", "email": "gro@smfgindia.example", "phone": "1800-102-5555"}},
]

DEFAULT_TENURE = 90
POLICY_MIN_SCORE = 600          # no lender cut-off may go below the platform policy cut-off
APR_CAP_ALL_IN = 36.0
LENDER_APR_FLOOR = 10.0           # platform cap, applied to the ALL-IN APR (interest + fees), not just the nominal rate
COOLING_OFF_DAYS = 3
KFS_VERSION = "kfs-engine-v2.0"


def all_in_apr(principal: float, interest: float, fee: float, days: int) -> float:
    """All-in annualised cost (simple-interest approximation, as in the KFS): (interest + fees) / principal / years."""
    return round((interest + fee) / max(principal, 1) * 365 / max(days, 1) * 100, 2) if principal else 0.0


def offer_menu(score: int, limit: int, base_apr: float, volatility: float, fraud_flagged: bool,
               decline_title: str | None = None,
               plan_for: Optional[Callable[[float, float], dict]] = None,
               under_review: bool = False,
               plan_at: Optional[Callable[[float, float, float], dict]] = None) -> list[dict[str, Any]]:
    """Neutral menu. The LSP never offers more than the policy limit: `principal` = the underwriting limit (rounded
    DOWN to ₹5,000) for every eligible lender. A seasonal-tolerant lender's larger amount is shown only as a
    `counter_offer` that needs that lender's own approval. Lender cut-offs never go below the 600 policy cut-off.
    Badges are computed from the eligible offers (lowest all-in APR, lowest total cost, fastest disbursal); the list is
    sorted by all-in APR with no paid ranking. The lender's processing fee is FIXED. If the all-in APR would exceed 36%,
    the lender's own rate is lowered to meet the cap (disclosed as the lender's pricing, never below 10%), otherwise
    the offer is ineligible. `max_flex_pct` is the highest Flex % that keeps the all-in APR within the cap with this
    lender (the slider is limited to it; `plan_at(principal, apr, pct)` prices a given %).
    `plan_for(principal, apr)` is the Flex-EDI plan, so tenure and interest match the KFS exactly."""
    seasonal = volatility > 0.6
    out = []
    for L in LENDERS:
        min_score = max(POLICY_MIN_SCORE, L["min_score"] - (40 if (L["seasonal_tolerant"] and seasonal) else 0))
        eligible = (not fraud_flagged) and (not under_review) and limit > 0 and score >= min_score
        principal = int(limit // 5000 * 5000) if eligible else 0
        apr = round(base_apr + L["apr_adj"], 2)
        fee = round(principal * L["fee_pct"] / 100 * 1.18, 2)
        pl = plan_for(principal, apr) if (plan_for and principal) else None
        days = pl["expected_days"] if pl else DEFAULT_TENURE
        interest = pl["interest"] if pl else round(total_repayable(principal, apr, days) - principal, 2)
        list_apr = apr
        apr_all = all_in_apr(principal, interest, fee, days)
        for _ in range(4):  # the lender prices its rate down to meet the all-in cap (fee unchanged)
            if not (eligible and pl and apr_all > APR_CAP_ALL_IN):
                break
            apr = math.floor((APR_CAP_ALL_IN - fee * 36500 / (principal * days) - 0.01) * 100) / 100
            if apr < LENDER_APR_FLOOR:
                break
            pl = plan_for(principal, apr)
            days, interest = pl["expected_days"], pl["interest"]
            apr_all = all_in_apr(principal, interest, fee, days)
        max_flex = None
        if eligible and plan_at and apr_all <= APR_CAP_ALL_IN:
            for pct in [15.0 - 0.5 * i for i in range(21)]:
                q = plan_at(principal, apr, pct)
                if all_in_apr(principal, q["interest"], fee, q["expected_days"]) <= APR_CAP_ALL_IN:
                    max_flex = pct
                    break
        reason = None
        if not eligible:
            reason = ("Circular-trading risk flag" if fraud_flagged
                      else "Under manual risk review" if under_review
                      else f"Score {score} below lender cut-off {min_score}" if score < min_score
                      else (decline_title or "No limit available"))
        elif apr_all > APR_CAP_ALL_IN or apr > APR_CAP_ALL_IN:
            eligible, reason = False, f"All-in APR {apr_all}% would exceed the {APR_CAP_ALL_IN:g}% cap at this lender's fixed fee"
        counter = None
        if eligible and L["seasonal_tolerant"] and seasonal:
            counter = {"amount_inr": int(limit * 1.1 // 5000 * 5000),
                       "text": f"{L['name']} may consider up to ₹{int(limit * 1.1 // 5000 * 5000):,} for seasonal merchants, "
                               f"subject to its own credit approval (not pre-approved)."}
        out.append({
            "lender_id": L["id"], "lender_name": L["name"], "badges": [], "eligible": eligible, "min_score": min_score,
            "principal": principal if eligible else 0, "apr_pct": apr, "all_in_apr_pct": apr_all if eligible else None,
            "processing_fee_pct": L["fee_pct"], "processing_fee_inr": fee if eligible else 0.0,
            "list_apr_pct": list_apr, "rate_reduced_for_apr_cap": eligible and apr < list_apr,
            "max_flex_pct": max_flex,
            "total_interest_inr": interest if eligible else 0.0,
            "total_cost_inr": round(interest + fee, 2) if eligible else None,
            "tenure_days": days, "disbursal_tat": L["disbursal"], "disbursal_rank": L["disbursal_rank"],
            "counter_offer": counter, "ineligible_reason": reason,
        })
    el = [o for o in out if o["eligible"]]
    if el:
        min(el, key=lambda o: (o["all_in_apr_pct"], o["total_cost_inr"]))["badges"].append("Lowest all-in APR")
        min(el, key=lambda o: o["total_cost_inr"])["badges"].append("Lowest total cost")
        min(el, key=lambda o: o["disbursal_rank"])["badges"].append("Fastest disbursal")
    # neutral display: eligible first, sorted by all-in APR; no paid ranking (RBI DLD 2025)
    return sorted(out, key=lambda o: (not o["eligible"], o["all_in_apr_pct"] or 0, o["total_cost_inr"] or 0, o["apr_pct"]))


def build_kfs(persona: dict, offer: dict, sim: dict, decision_id: str = "", lang: str = "en",
              today: date | None = None, overrides: dict[str, dict] | None = None) -> dict[str, Any]:
    """KFS for one lender offer. `sim` is flex_edi_engine.simulate() for this offer's principal and APR: the tenure,
    interest, total payable, max-tenure conversion and Trust Charter are all taken from it (one source of truth)."""
    L = next(l for l in LENDERS if l["id"] == offer["lender_id"])
    principal = offer["principal"]
    fee = offer["processing_fee_inr"]
    inp, ten, mt = sim["inputs"], sim["tenure"], sim["max_tenure"]
    flex_pct, floor, cap = inp["flex_pct"], inp["floor"], inp["cap"]
    expected_days, max_days = ten["expected_days"], ten["max_days"]
    interest = ten["expected_interest_inr"]
    today = today or app_today()
    apr_all = all_in_apr(principal, interest, fee, expected_days)
    cool_end = today + timedelta(days=COOLING_OFF_DAYS)
    first_ded = cool_end + timedelta(days=1)
    core = {
        "kfs_version": KFS_VERSION,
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
            "annual_percentage_rate_pct": apr_all,
            "apr_cap_note": f"Platform cap: all-in APR (interest + fees) ≤ {APR_CAP_ALL_IN:g}%.",
            "tenure_days": expected_days,
            "expected_tenure_days": expected_days,
            "max_tenure_days": max_days,
            "tenure_note": ten["note"],
            "hits_max_tenure": ten["hits_max_tenure"],
            "max_tenure_conversion": mt,
            "processing_fee_inr": fee,
            "processing_fee_note": f"{offer['processing_fee_pct']}% + 18% GST, deducted upfront (fixed)",
            "rate_note": (f"Lender's pricing: list rate {offer.get('list_apr_pct')}% reduced to {offer['apr_pct']}% so the "
                          f"all-in APR stays within {APR_CAP_ALL_IN:g}%" if offer.get("rate_reduced_for_apr_cap") else None),
            "total_interest_inr": interest,
            "total_amount_payable_inr": ten["expected_total_repayable"],
            "cost_vs_fixed_edi": sim["cost_comparison"],
            "scenarios": [{**sc, "apr_all_in_pct": round((sc["interest_inr"] + fee) / max(principal, 1) * 365 / sc["days"] * 100, 2)}
                          for sc in sim["scenarios"]],
            "scenario_note": "The cost of a Flex-EDI loan depends on your future sales. Look at the TOTAL PAYABLE first: it "
                             "is highest in the worst case (nothing repaid by day "
                             f"{max_days}, the balance then converted to a fixed EDI). A longer tenure spreads the fixed "
                             "fee over more days, so the annualised APR is lower even though you pay more in total.",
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
            "period_days": COOLING_OFF_DAYS,
            "starts_on": today.isoformat(),
            "ends_on": cool_end.isoformat(),
            "first_deduction_on": first_ded.isoformat(),
            "text": (f"Cooling-off: {COOLING_OFF_DAYS} days, from disbursal ({today.isoformat()}, assumed same day) to the end "
                     f"of {cool_end.isoformat()}. During it nothing is deducted. To exit, repay the principal plus interest "
                     f"for the days used; there is no penalty and the processing fee is refunded (no third-party cost is "
                     f"retained). The first Flex-EDI deduction is on {first_ded.isoformat()}."),
        },
        "recovery": {
            "agents": "No recovery agent is engaged while Flex-EDI deductions run. If the loan converts after day "
                      f"{max_days}, recovery is by the lender's own staff or its RBI-compliant agency (simulated: "
                      f"'{L['name'].split(' ')[0]} Collections'); the agency name is notified to you in advance.",
            "conduct": "Contact only 8 am–7 pm, no harassment or contact of third parties, agents carry an ID and "
                       "authorisation letter (RBI Fair Practices Code / outsourcing directions).",
        },
        "privacy_policy": {"lender": f"https://{L['id'].replace('_', '')}.example/privacy",
                           "lsp": "https://paytm.example/lending/privacy",
                           "note": "Data is stored in India and used only for the consented purpose."},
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
        "first_due_date": first_ded.isoformat(),
    }
    for section, vals in (overrides or {}).items():  # product-specific terms (e.g. the Bridge) are part of the hash
        core[section] = {**core.get(section, {}), **vals}
    digest = hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    kfs = {"kfs_id": f"KFS-{offer['lender_id'].upper()[:4]}-{digest[:10].upper()}", "kfs_sha256": digest, **core,
           "lang": lang, "labels": LABELS.get(lang, LABELS["en"]),
           "translations": TRANSLATIONS_HI if lang == "hi" else {}}
    return kfs


def sanction_letter(kfs: dict, sanction_id: str) -> dict[str, Any]:
    """Sanction-letter stub issued in the lender's name (the e-sign / mandate steps are simulated)."""
    loan = kfs["loan"]
    return {
        "sanction_id": sanction_id, "issued_by": kfs["lender"]["name"], "on_behalf_via": "Paytm (LSP)",
        "borrower": kfs["borrower"], "kfs_id": kfs["kfs_id"], "kfs_sha256": kfs["kfs_sha256"],
        "principal_inr": loan["principal_inr"], "nominal_rate_pct": loan["nominal_interest_rate_pct"],
        "all_in_apr_pct": loan["annual_percentage_rate_pct"], "expected_total_payable_inr": loan["total_amount_payable_inr"],
        "flex_edi_pct": kfs["repayment"]["flex_edi_pct"], "cooling_off_ends": kfs["cooling_off"]["ends_on"],
        "first_deduction_on": kfs["cooling_off"]["first_deduction_on"],
        "status": "SANCTIONED (simulated: e-sign, mandate registration and disbursal are not integrated)",
        "terms": "This sanction is governed by the Key Fact Statement identified above; any change needs a fresh KFS.",
    }


LABELS: dict[str, dict[str, str]] = {
    "en": {"title": "Key Fact Statement", "A": "A. Loan details", "B": "B. Repayment: Flex-EDI", "C": "C. Charges",
           "D": "D. Borrower protections", "E": "E. Grievance redressal", "F": "F. Recovery and privacy",
           "principal": "Sanctioned principal", "apr": "Annual Percentage Rate (APR, all-inclusive)",
           "total": "Total amount payable", "net": "Net amount disbursed", "cooling": "Cooling-off / look-up",
           "recovery": "Recovery agents", "privacy": "Privacy policy", "accept": "Accept"},
    "hi": {"title": "मुख्य तथ्य विवरण (KFS)", "A": "क. ऋण विवरण", "B": "ख. चुकौती: फ्लेक्स-EDI", "C": "ग. शुल्क",
           "D": "घ. उधारकर्ता सुरक्षा", "E": "ङ. शिकायत निवारण", "F": "च. वसूली और गोपनीयता",
           "principal": "स्वीकृत मूलधन", "apr": "वार्षिक प्रतिशत दर (APR, सभी शुल्क सहित)",
           "total": "कुल देय राशि", "net": "खाते में मिलने वाली राशि", "cooling": "कूलिंग-ऑफ अवधि",
           "recovery": "वसूली एजेंट", "privacy": "गोपनीयता नीति", "accept": "स्वीकार करें"},
}

TRANSLATIONS_HI: dict[str, str] = {
    "cooling_off": "कूलिंग-ऑफ: वितरण से 3 दिन। इस दौरान कोई कटौती नहीं होगी। बाहर निकलने के लिए मूलधन और इस्तेमाल किए "
                   "गए दिनों का ब्याज चुकाएँ; कोई जुर्माना नहीं, प्रोसेसिंग शुल्क वापस।",
    "no_sales_day": "जिस दिन बिक्री शून्य हो, उस दिन कोई कटौती नहीं।",
    "prepayment": "कभी भी पूरा चुका सकते हैं; कोई फोरक्लोज़र शुल्क नहीं।",
    "penal_charges": "फ्लेक्स-EDI पर कोई दंड शुल्क नहीं।",
    "other_charges": "इस KFS में लिखे शुल्क के अलावा कोई शुल्क नहीं।",
    "recovery": "फ्लेक्स-EDI कटौती चलते समय कोई वसूली एजेंट नहीं। संपर्क केवल सुबह 8 से शाम 7 बजे तक, कोई उत्पीड़न नहीं।",
    "privacy": "आपका डेटा भारत में रखा जाता है और केवल आपकी सहमति वाले उद्देश्य के लिए उपयोग होता है।",
    "disbursal": "पैसा सीधे ऋणदाता से आपके बैंक खाते में आता है; Paytm के किसी पूल खाते से नहीं।",
}
