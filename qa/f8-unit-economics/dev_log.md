# F8 Unit economics dev log

## Round 1 fixes (score_round1.md, 66/100)
`backend/unit_economics.py` is rewritten around Paytm as LSP and distributor. Inputs are strict, with `extra=forbid`, DLG ≤ 5 and APR ≤ 36.
1. **Revenue and DLG.** Revenue is lender-paid: a share of the processing fee (60% default; Bridge loans have a ₹0 fee, and the forgone fee is shown), a share of the interest collected (8%), and a collection fee on collected amounts (0.5%). "Who pays what" is listed, and the borrower all-in APR is checked against 36% (31.98% at base).
   - `dlg_pct` (0–5, default 3): the DLG payout is min(DLG %, loss rate) × ticket. DLG capital is estimated from the average outstanding, and the return on DLG capital is shown. The copy now says "off balance sheet except DLG" (README and PITCH updated).
2. **Losses.** Live scorecard `pd_at()` at band mid-scores × the approved mix (a labelled hypothesis) → annual PD, scaled to the tenure, × LGD 65% × (1 − Flex reduction, 20%, with its F3 back-test source and caveat). A PD-stress multiplier is available.
3. **Cost to serve.** ₹500 per loan with a slider, itemised: KYC, e-sign, bureau, mandate, nudges, collections, support, cloud. Plus ₹6 scoring per eligible merchant.
4. **Consistency.** `GET /api/economics/defaults` derives ticket (₹62,500), tenure (93 days), APR (23.31%) and fee (2.21%) from the live demo book at the priced lenders; the UI loads them. Cycles = 1 + (365/tenure − 1) × repeat %.
5. **Sensitivity.** bear/base/bull, a tornado of ±20% on 14 levers (sorted by swing), and the break-even loss rate (bisection; "never" when the DLG cap keeps Paytm's loss below its revenue).
6. **Illustrative block.** Partner fraud-loss avoided and the retention note are clearly labelled ILLUSTRATIVE and are not in net. Funnel levers are marked as hypotheses in the UI.
7. **Tests:** `backend/tests/test_unit_economics.py` has 6 tests: base-case recompute by hand, the scorecard-derived loss rate, the DLG cap, net falling as losses rise plus break-even (checked by an independent bisection), scenario ordering and the tornado, and endpoint validation (DLG 6, APR 40, unknown scenario, old fields 422) with defaults matching the request defaults.
- **Key numbers (base).** ₹657.56 net per loan (105 bps). ₹19.77 Cr a year on ₹1,922 Cr disbursed. Expected loss 0.343% per loan vs break-even 1.384% (4.0× headroom). Bear ₹1.72 Cr, bull ₹33.93 Cr. Top tornado levers: ticket, fee %, fee share. The old ₹98.6 Cr is retired: the margin is thin but positive.
- **Gates:** pytest 220 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. checkout e2e FAILURES: 0. Headless check of the Paytm Profit tab (per-loan P&L, tornado, bear toggle, illustrative block): 0 console errors.
