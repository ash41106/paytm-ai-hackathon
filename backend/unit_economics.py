"""Paytm's direct P&L as an LSP: fee income, NBFC loss savings, Soundbox retention LTV and ₹0 CAC.

The assumptions are listed in the response so judges can check every rupee.
"""
from __future__ import annotations

from typing import Any

CR = 1e7  # ₹1 crore

ORIGINATION_FEE = 0.020         # 2.0% of disbursed volume
SERVICING_FEE = 0.0075          # 0.75% of repaid volume
LOAN_CYCLES_PER_YEAR = 3        # 90-day working-capital loans, renewed
BASE_NPA = 0.060                # traditional fixed-EDI MSME book
FRAUD_ATTEMPT_RATE = 0.025      # share of applications showing GMV-inflation / circular trading
SOUNDBOX_RENT = 125             # ₹ / month
BASE_LIFETIME_MONTHS = 18
RETENTION_MULT = 2.4
TRAD_CONVERSION = 0.035         # conversion of a traditional, form-heavy lending funnel
UNDERWRITING_COST_PER_MERCHANT = 6.0  # ₹ / scored merchant / year (compute + bureau pings)


def simulate(active_soundbox_merchants: int, eligible_pct: float, offer_conversion_pct: float,
             avg_loan_ticket_inr: float, flex_edi_npa_reduction_bps: float,
             fraud_graph_prevention_pct: float) -> dict[str, Any]:
    eligible = active_soundbox_merchants * eligible_pct / 100
    borrowers = eligible * offer_conversion_pct / 100
    disbursed = borrowers * avg_loan_ticket_inr * LOAN_CYCLES_PER_YEAR

    npa_pulse = max(0.005, BASE_NPA - flex_edi_npa_reduction_bps / 10000)
    repaid = disbursed * (1 - npa_pulse)

    origination = disbursed * ORIGINATION_FEE
    servicing = repaid * SERVICING_FEE
    npa_saved = disbursed * (BASE_NPA - npa_pulse)
    fraud_prevented = disbursed * FRAUD_ATTEMPT_RATE * fraud_graph_prevention_pct / 100
    # Each prevented loss lets Paytm negotiate a higher LSP take-rate; count 10% of partner savings as upside
    take_rate_upside = 0.10 * (npa_saved + fraud_prevented)

    lifetime_gain_months = BASE_LIFETIME_MONTHS * (RETENTION_MULT - 1)
    retention_ltv = borrowers * SOUNDBOX_RENT * lifetime_gain_months
    retention_annual = borrowers * SOUNDBOX_RENT * 12 * (1 - 1 / RETENTION_MULT)
    scoring_cost = eligible * UNDERWRITING_COST_PER_MERCHANT
    cac = 0.0

    net_revenue = origination + servicing + retention_annual + take_rate_upside - scoring_cost - cac

    trad_borrowers = eligible * TRAD_CONVERSION
    trad_disbursed = trad_borrowers * avg_loan_ticket_inr * LOAN_CYCLES_PER_YEAR
    trad_rev = trad_disbursed * ORIGINATION_FEE + trad_disbursed * (1 - BASE_NPA) * SERVICING_FEE
    trad_cac = trad_borrowers * 1800  # paid digital acquisition per borrower

    def cr(x: float) -> float:
        return round(x / CR, 2)

    return {
        "kpis": {
            "annual_net_revenue_cr": cr(net_revenue),
            "origination_fee_cr": cr(origination),
            "servicing_fee_cr": cr(servicing),
            "npa_loss_prevented_cr": cr(npa_saved),
            "fraud_loss_prevented_cr": cr(fraud_prevented),
            "partner_value_cr": cr(npa_saved + fraud_prevented),
            "take_rate_upside_cr": cr(take_rate_upside),
            "retention_ltv_uplift_cr": cr(retention_ltv),
            "retention_annual_cr": cr(retention_annual),
            "scoring_cost_cr": cr(scoring_cost),
            "cac_inr": cac,
            "disbursed_cr": cr(disbursed),
            "borrowers": int(borrowers),
            "eligible_merchants": int(eligible),
            "npa_pulse_pct": round(npa_pulse * 100, 2),
            "revenue_per_borrower_inr": round(net_revenue / borrowers, 0) if borrowers else 0,
        },
        "comparison": [
            {"metric": "Offer Conversion %", "traditional": round(TRAD_CONVERSION * 100, 2), "pulsecredit": offer_conversion_pct},
            {"metric": "NPA Rate %", "traditional": round(BASE_NPA * 100, 2), "pulsecredit": round(npa_pulse * 100, 2)},
            {"metric": "Paytm Rev / Merchant (₹ '00)",
             "traditional": round((trad_rev - trad_cac) / eligible / 100, 2) if eligible else 0,
             "pulsecredit": round(net_revenue / eligible / 100, 2) if eligible else 0},
        ],
        "waterfall": [
            {"name": "Origination 2.0%", "value": cr(origination)},
            {"name": "Servicing 0.75%", "value": cr(servicing)},
            {"name": "Retention (rent)", "value": cr(retention_annual)},
            {"name": "Take-rate upside", "value": cr(take_rate_upside)},
            {"name": "Scoring cost", "value": -cr(scoring_cost)},
        ],
        "assumptions": {
            "origination_fee_pct": round(ORIGINATION_FEE * 100, 2), "servicing_fee_pct": round(SERVICING_FEE * 100, 2),
            "loan_cycles_per_year": LOAN_CYCLES_PER_YEAR, "baseline_npa_pct": round(BASE_NPA * 100, 2),
            "fraud_attempt_rate_pct": round(FRAUD_ATTEMPT_RATE * 100, 2), "soundbox_rent_inr_month": SOUNDBOX_RENT,
            "baseline_lifetime_months": BASE_LIFETIME_MONTHS, "retention_multiplier": RETENTION_MULT,
            "traditional_conversion_pct": round(TRAD_CONVERSION * 100, 2), "take_rate_share_of_partner_savings_pct": 10,
            "balance_sheet_risk": "None. Paytm is an LSP; the NBFC partners book the loans.",
        },
    }
