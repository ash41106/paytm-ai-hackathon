# F3 Flex-EDI dev log

## Round 2 (responding to score_round1.md, 70/100)
Changes
- `backend/flex_edi_engine.py` rewritten around one `plan()`: a fixed-point tenure (simple interest for the days used), replaying the 90-day history. The Flex balance in the back-test starts from that total. `total_repayable`, `tenure.expected_total_repayable`, `cost_comparison.flex.total`, the KFS `total_amount_payable_inr` and the offer cards are now all the same number.
- Max tenure: `hits_max_tenure` plus `max_tenure{residual_inr, conversion_edi_inr, conversion_interest_inr, conversion_days}`. The conversion interest is included in the total, and expected days = 180+30. The "~" fudge is gone and the UI shows a warning (Merchant slider, Risk card, KFS tenure row).
- Slow days: on a day below the floor only flex% × sales is taken. The gap is carried forward with no penalty and caught up on good days, capped at 1.25 × flex% of that day's sales and at the daily cap. A zero-sales day takes ₹0 and accrues no carry. New outputs: `flex_carried_forward` per row, `summary.flex_carried_forward_inr` and `flex_subfloor_days`.
- Calibration: the default is the LARGEST % whose expected tenure is ≥ 90 days. Because total(d)/d falls as d grows, the average deduction is always ≤ the fixed EDI. For a fast payer (even 5% finishes in under 90 days), the `vs_fixed.text` disclosure explains that the per-day amount is higher but the total is lower.
- Same basis: Fixed and Flex days-to-repay and expected bounce charges both come from replaying the same 90-day history from day 1. The 30-day chart is labelled as a back-test. "Survival uplift" is replaced by `stress_days_avoided` and its percentage, with `stress_day_definition` (tooltip). The note on the Fixed model's NACH assumption is shown.
- `cost_comparison` (principal, interest, expected bounce charges, total, days) appears in the slider card, the Risk chart card and the KFS (B2).
- Trust Charter: `trust_charter` has 6 items (₹0 no-sale day, daily cap, max share of sales, no bounce or penal charges, simple interest, free prepayment), each with a computed `proof` and `verified`. It is shown in the Merchant tab under the slider and in the KFS (B3). No pause option is claimed (not implemented).
- `main.py`: a `model_validator` returns 422 when cap < floor. The illustrative APR is clamped to 10–36 (Vikram 41.88 → 36). Offers use `plan_for`. The KFS is built from `simulate()`.
- UI: the slider shows an error state instead of failing silently (with a stale-response guard), the chart has dual axes, and the copy states which principal and APR the slider prices.
- New `FlexParts.tsx` (CostCompare, MaxTenureWarning, TrustCharter). `types.ts` updated.

Key numbers (default %)
| Persona | Flex % | Days | Avg/day vs EDI | Flex total | Fixed total (bounces) | 30d bounces F/X | Stress F/X |
|---|---|---|---|---|---|---|---|
| Ramesh | 12.5 | 92 | 689.72 ≤ 704.21 | 63,454.16 | 63,851.07 (2) | 1/0 | 1/0 |
| Priya | 8.5 | 96 | 725.66 ≤ 770.80 | 69,663.76 | 71,968.27 (11) | 7/0 | 10/0 |
(Vikram is rejected: Risk tab only, as a hypothetical ₹50k loan at an APR clamped to 36%.)
Ramesh at 5%: hits the 180-day max, the residual converts to a fixed EDI, 210 days in total.

Gates: pytest 125 passed (79 existing; one bound deliberately updated to "≥ 90 and ≤ 100" for the new calibration, plus 46 new in `test_flex_edi.py`). `npm run build` OK. smoke_test on :8100 gives FAILURES: 0. checkout e2e gives FAILURES: 0. A headless check (scratchpad `e2e/f3dev.cjs`) of the 3 personas covered the charter (6 items), the cost table, the 5% max-tenure warning, the KFS charter and cost table, and the Risk back-test label, with 0 console errors.
