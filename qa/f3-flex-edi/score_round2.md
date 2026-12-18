# F3 Flex-EDI: tester score, round 2

Test setup: backend on :8100 with a separate test DB (deleted afterwards), UI on :5180, headless Chrome. My own processes were stopped by PID; the demo on :8000 and :5173 was not touched. pytest: **125 passed**. test_flex_edi.py has 21 test functions; with parametrization that gives the 46 new cases.

## What I verified independently
- **One repayable total everywhere.** The sim total, tenure.expected_total_repayable, cost_comparison.flex.total, `flex_out[0] + ded[0]`, the lender card (principal + interest) and the KFS `total_amount_payable_inr` all match for every eligible lender. Examples: Ramesh at Aditya Birla 63,454.16 for 92 days; Ramesh at Hero 63,151.69; Priya at Aditya Birla 69,663.76 for 96 days. A re-sim at the same P, APR and % reproduces each KFS. Pass.
- **Max-tenure conversion** (Ramesh at 5%): residual ₹17,053.54 on day 180. My recompute of the interest is 17,053.54 × 22.84% × 30/365 = 320.14 (matches). The total of 60,000 × (1 + 0.2284 × 180/365) + 320.14 = 67,078.28 also matches, and the tenure is 210 days. The UI warning shows. Pass. Minor: during the conversion window the EDI could itself bounce, and that is not modelled.
- **Carry-forward and max share.** 300 random messy histories (zeros, large swings, P from 5k to 3 lakh, every % on the grid): the fixed point converged every time (a re-replay of the total ends on exactly the reported day with 0 residual). Every share above 1.25 × flex% was a paisa-rounding artefact (e.g. 353.48/3,770.41 is 9.375%), not a breach. Priya at 8.5%: 9 days below the floor, ₹845.78 carried forward, top share 10.63%, which is at the 10.625% limit. Pass.
- **Ramesh average vs EDI:** ₹689.72 ≤ ₹704.21 (rule `avg_le_edi`). Priya ₹725.66 ≤ ₹770.80. Carry-over item **closed**. The fast-payer disclosure text appears at 15% and when P = ₹1,000.
- **Same basis:** both plans replay the same 90-day history from day 1. Fixed: Ramesh 92 days with 2 bounces; Priya 101 days with 11 bounces. Pass.
- **422 validation:** cap < floor, cap 499 and flex 4.9 return 422. floor = cap = 500 is accepted, which is correct. All-zero settlements: no crash, the result reports hits_max at 210 days.
- **UI:** the slider updates live (Ramesh 13% → 6% takes the headline card from 92 to 210 days and shows the warning). The Trust Charter shows for Ramesh and Priya. The "Fixed EDI vs AI Flex-EDI: back-test" chart renders for all 3 personas. **0 console errors.**

## Issues found
1. **The savings claim rests on bounce charges under a no-buffer assumption.** Flex interest is actually *higher*: Ramesh 3,454 vs 3,379 (+₹75), Priya 4,664 vs 4,372 (+₹291). The whole of "Flex saves ₹397 / ₹2,305" comes from expected bounces under "no bank balance behind NACH". That assumption is disclosed, but the cost table headline is not caveated. Fixed is also priced at 90 days of interest even though its replay runs to 101 days, so the comparison is not a strict like-for-like.
2. **Flex stress days are 0 by construction.** The highest possible share is 15% × 1.25 = 18.75%, below the 30% stress threshold, so Flex can never register a stress day. The "33.3% liquidity-stress days avoided" figure is a definitional artefact, not an outcome. Say "structurally capped at 18.75% of sales", or use a metric Flex can fail (e.g. retained cash below the day's median cost).
3. **The "floor" is no longer a floor.** It only triggers the carry-forward, but the slider still shows "floor ₹150" (MerchantView) and the KFS still has `daily_floor_inr`. Rename it to "minimum target / carry trigger".
4. **Wrong copy at 15%:** the all-zero (or max-%) note says "Choose a higher %" when 15% is already the maximum (flex_edi_engine.py:256-259).
5. **The headline card mixes lenders:** "from 20.84% p.a. · 92-day" is Hero's rate, while the slider prices 22.84% (Aditya Birla). The tenures coincide today, but the copy should name the lender being priced.
6. Charter decimals such as "15.625%" (flex_edi_engine.py:169) read like a fudge. Round to 1 dp, rounding down for the promise.

## Real-life readiness
- **Collection mechanics.** The model assumes a split from the Soundbox settlement *before payout* (a lien or escrow on the settlement account). In reality:
  - (a) That needs an NBFC–Paytm Payments/PA escrow arrangement and a collections waterfall. Under RBI DLD 2025 repayment must flow to the RE's account, not through an LSP pool. None of this is modelled or documented.
  - (b) Settlement is T+1 (or instant on request): the deduction applies to a batch, not a "day", and there is no handling of weekends or holidays.
  - (c) Refunds and chargebacks after the deduction leave the merchant with net-negative cash; the rule does not net them.
  - (d) **Routing evasion:** a merchant can push sales to another QR, a personal VPA or cash. Then Flex collects ₹0 at no penalty, and the 180-day backstop is the only control. An evasion detector is needed (settlement drop vs. footfall/Soundbox heartbeat, new VPAs on the merchant's device), plus a backup UPI-Autopay/NACH mandate, used only for the conversion phase and disclosed in the KFS.
  - (e) Partial or failed splits (PA downtime) are not idempotent or reconciled.
- **Regulation.**
  - The RBI penal-charges circular (Aug 2023, effective 2024) is met for Flex: no penal interest, no capitalisation. The Fixed ₹236 is described as "not capitalised", which is good.
  - **KFS/APR for a variable tenure:** the APR is computed on a single *expected* tenure. A compliance officer will ask for an APR and total payable under at least a slow, expected and fast scenario, plus the worst case at 180+30 days, because the merchant's cost is not fixed at sanction. The repayment schedule annex in the KFS is also missing.
  - The carry-forward "catch-up" is a change to the repayment amount triggered by the merchant's own sales; it must appear in the KFS as a formula. It is in the charter but not in a KFS clause.
- **Messy data.** The calibration replays 90 days *cyclically*, so a festival spike in the window inflates the expected repayment speed for the next 90 days (in-sample, no seasonality haircut). Merchants with fewer than 90 days, missing days (outages are counted as zero-sales days and pay ₹0 forever), duplicate txns and reversals are not cleaned before replay. Max share and carry-forward hold mathematically (fuzz-tested), but only on the clean daily series.
- **Risk-head acceptance.** Not yet. The calibration picks the % from a point estimate on the same 90 days with no stress haircut (e.g. P20 sales), no out-of-sample back-test across a merchant cohort, and no expected-loss view of the 180-day residual (Ramesh at 5% leaves 28% of the principal to a fixed EDI, which is exactly the merchant who could not pay). Interest income also falls when tenure stretches, but the NBFC's cost of funds and capital do not, so pricing and the ₹2,000 cap need sign-off with stated assumptions.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 22 | Totals are consistent, conversion is priced, the fixed point and max share hold under fuzzing. Fixed interest is not extended for bounce delays, and the "choose higher %" copy is wrong at 15%. |
| Problem-statement fit | 25 | 21 | The Trust Charter with proofs, ₹0 on zero-sales days and avg ≤ EDI are exactly "credit they trust". The savings claim rests on bounce charges, and the stress metric is rigged by design. |
| Robustness and security | 15 | 11 | 422s and the APR clamp are fixed. No routing-evasion control, no refund netting, no T+1 batching. |
| UX and demo value | 20 | 17 | Clear back-test label, warning, cost table, 0 console errors. The floor wording is stale, the headline mixes lenders, and the charter uses 3 decimals. |
| Code quality and tests | 15 | 13 | One `plan()` as the single source of truth, 46 new tests, all gates green. No tests for real-data hygiene or scenario APR. |
| **Total** | **100** | **84** | Real-life gaps cost about 6 points across Fit, Robustness and Correctness. |

## Prioritised fix list
1. **flex_edi_engine.py:228-230 and RiskUnderwriterView.tsx:180** replace or caveat the stress metric that Flex can never fail. At minimum, show "Flex share is structurally ≤ 1.25 × flex% (< 30%)" next to it.
2. **flex_edi_engine.py:284-292 and FlexParts.tsx CostCompare** split the saving into "interest difference (+₹75 for Flex)" and "expected bounce charges avoided (assumes no bank buffer)". Add a sensitivity row for a Fixed borrower with a 1-EDI bank buffer.
3. **kfs_engine.py build_kfs** add scenario APR and total payable (slow P20 sales, expected, worst case 180+30 days), the carry-forward and catch-up formula as a KFS clause, and a repayment schedule annex.
4. **Calibration (flex_edi_engine.py:121-134)** calibrate on a haircut series (e.g. P25 rolling or ×0.8 of the de-seasonalised series), not the raw cyclic 90 days, and expose the expected-loss of the 180-day residual to the risk view.
5. **Collections design (HANDOVER Production roadmap plus code stubs)** escrow/split on the RE's settlement account, T+1 batch deduction, refund/chargeback netting, idempotent split ids with reconciliation, and a backup UPI-Autopay mandate for the conversion phase, disclosed in the KFS.
6. **Evasion detection:** flag a settlement drop of more than X% vs the trailing median while Soundbox activity continues, or new receiving VPAs; then trigger a review or the backup mandate.
7. **Data hygiene before replay:** separate outage days from true zero-sales days, dedupe txns, net reversals, and set a minimum history (e.g. 60 days, otherwise a conservative default %).
8. **flex_edi_engine.py:256-259** when flex_pct == FLEX_MAX, say "reduce the amount" instead of "choose a higher %". **flex_edi_engine.py:169** round the share down to 1 dp. **MerchantView** rename "floor" to "carry trigger", and name the lender the slider prices.
9. **Fixed comparator (flex_edi_engine.py:202-206)** charge interest for the actual days of the Fixed replay (101, not 90) for symmetry, or state that it is not charged.
