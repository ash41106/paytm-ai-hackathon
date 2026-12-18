# F8 Paytm unit economics: tester score, round 1

Scope: backend/unit_economics.py (97 lines), `POST /api/economics/simulate`, PaytmProfitView.

Test setup: direct engine calls with `PULSE_DEMO_DATE=2026-12-19`, plus backend :8100 and UI :5180 in headless Chrome. The test DB was deleted and only my own PIDs were stopped. The Profit tab renders, the 6 sliders update the totals live (3M → 20M merchants takes revenue from ₹98.6 Cr to ₹328.6 Cr), and there are **0 console errors**.

## Independent recompute (base case: 3M merchants, 35% eligible, 12% conversion, ₹75k ticket, 180 bps, 85%)
- Eligible 1.05M, borrowers 1,26,000, disbursed 1,26,000 × ₹75k × 3 cycles = **₹2,835 Cr** (matches).
- Origination 2% = ₹56.7 Cr. Servicing 0.75% × repaid (NPA 4.2%) = ₹20.37 Cr. Retention (annual) = 1,26,000 × ₹125 × 12 × (1 − 1/2.4) = ₹11.02 Cr. Take-rate upside 10% × (₹51.03 Cr + ₹60.24 Cr) = ₹11.13 Cr. Scoring −₹0.63 Cr. **Net ₹98.59 Cr** (matches).

The arithmetic is right. The question is whether a CFO would believe the model.

## Would a Paytm CFO or investor believe it? Material issues
1. **DLG/FLDG is missing, and "zero balance-sheet risk" is wrong for Paytm's actual model.** Paytm's merchant-loan distribution runs with partners where the LSP may provide a **Default Loss Guarantee capped at 5% of the portfolio** (RBI DLG guidelines, June 2023). At a modelled NPA of 4.2%, a 5% DLG means **Paytm absorbs nearly all credit losses**: about ₹119 Cr on ₹2,835 Cr, which is larger than the entire modelled net revenue (₹98.6 Cr). The model needs a DLG % input (0–5%), an expected DLG payout = min(DLG cap, loss rate) × disbursed, and the DLG collateral as capital tied up. "Balance sheet risk: None" (unit_economics.py:95, the UI subtitle) must go unless DLG = 0 is explicitly assumed.
2. **The loss rates are not linked to the credit model.** The baseline NPA is 6% and "Flex reduces it by 180 bps" is a slider assumption with no source. The scorecard has calibrated PDs per band (1–12%; the demo personas have PD 0.6% and 4.0%). The portfolio loss should be the band-mix-weighted PD × LGD of the approved book, with Flex's effect shown as an estimate with a stated source or back-test, not a free lever.
3. **The fraud "loss prevented" (₹60.2 Cr) assumes 2.5% of disbursed volume is fraud with 100% loss and 85% caught.** None of these numbers is sourced, and it is the largest "value" tile. It is partner value, not Paytm revenue (shown separately, which is correct), but the headline card puts it next to the revenue lines.
4. **CAC ₹0 is not credible.** There are nudge, push and Soundbox-voice costs, KYC/e-sign/mandate costs (₹30–100 per loan), the bureau pull, collections ops, grievance handling, cloud costs, and the fee-free Bridge from F6 (forgone fee). Production lending has a per-loan cost of ₹300–800 even with free acquisition. Use an "all-in cost to serve per loan" input.
5. **Inconsistent with F1–F6:**
   - The ticket is ₹75k, but the demo limits are ₹60–65k and the Bridge is ₹36k.
   - "3 cycles/year of 90-day loans", but the Flex tenures are 92–96 days, plus the Bridge.
   - Origination 2% is charged as Paytm's fee, while the KFS shows the *lender's* processing fee of 1.5–2.25% charged to the merchant, and the Bridge has a ₹0 fee. The model must say who pays Paytm's 2% (the lender, out of its fee or rate) and show that the lender's economics still work at the 36% all-in cap.
   - Paytm's servicing or collection fee on a ₹0-fee Bridge is not reflected.
6. **The retention LTV (₹39.7 Cr tile) uses a 2.4× lifetime multiplier with no source.** It is shown as an "uplift" tile, while the waterfall uses the annual figure (₹11 Cr). Showing both invites double-counting by a reader.
7. **No sensitivity or uncertainty.** There are sliders, but no tornado chart, no bear/base/bull cases, and no break-even (e.g. the loss rate at which the DLG payout exceeds fee income).
8. **The funnel is plausible but unsourced.** 35% eligible and 12% conversion against a "traditional 3.5%" baseline; cite sources or label them as hypotheses. The `comparison` also mixes units (₹'00 per merchant).
9. **No tests** for unit economics (0 matches in backend/tests). The endpoint is unauthenticated, which is fine for portfolio data without PII, but it should still sit behind staff auth for consistency.

## Real-life readiness
- **Paytm's disclosed model:** distribution and collection fee income from lending partners; a DLG/FLDG to some partners (capped at 5%); no balance-sheet lending. The current model captures the fee lines, not the DLG risk, which is what investors focus on.
- **Regulation:** DLG ≤ 5%, recognised only in the cash/FD/BG forms, and the RE must disclose it. The KFS should mention the DLG arrangement (DLD 2025 requires the LSP's DLG to be disclosed on the RE's website).

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 15 | The arithmetic is right; the model omits DLG, CAC and cost to serve, and is inconsistent with the F3/F5/F6 terms. |
| Problem-statement fit | 25 | 18 | "Grow the book" is shown, but the risk side is missing and the loss rate is unlinked to underwriting. |
| Robustness and security | 15 | 10 | Validated inputs; no tests; no auth (not sensitive). |
| UX and demo value | 20 | 15 | Live levers and a clear waterfall. "Zero balance-sheet risk" and CAC ₹0 would be challenged by any finance judge. |
| Code quality and tests | 15 | 8 | Readable and documented assumptions, but magic constants and no tests. |
| **Total** | **100** | **66** | |

## Prioritised fix list
1. **unit_economics.py:** add a `dlg_pct` input (0–5, default e.g. 3 or 5 to match Paytm's practice) and `dlg_payout = min(dlg_pct, loss_rate) × disbursed` as a cost line. Show DLG capital tied up and the return on it, and remove "zero balance-sheet risk" (say "off balance sheet except DLG up to X%").
2. Derive the loss rate from the scorecard band PDs × the approved-mix × LGD (e.g. 65%). Show the Flex reduction as "estimated from back-tested bounce reduction", with the source F3 numbers.
3. Replace CAC ₹0 with a cost-to-serve per loan (KYC/e-sign/mandate, bureau, nudges, collections, support, cloud), default ₹400–600 with a slider.
4. Consistency: the default ticket comes from the demo book (₹60–65k), tenure-based cycles (365 / 94 days), a Bridge share with ₹0 fee, and "who pays Paytm's 2%" (lender-paid distribution fee within the KFS APR cap).
5. Sensitivity: a bear/base/bull toggle, a tornado chart (the effect of ±20% on each lever), and the break-even loss rate.
6. Label the funnel, fraud-rate and retention-multiplier assumptions as hypotheses with sources or "to be validated". Remove the LTV tile, or mark it non-additive.
7. Add `backend/tests/test_unit_economics.py` covering the base-case recompute, DLG payout ≤ 5% of disbursed, net revenue falling when the loss rate rises, input validation, and the break-even maths.
