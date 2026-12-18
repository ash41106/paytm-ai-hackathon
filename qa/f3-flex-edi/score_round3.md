# F3 Flex-EDI: tester score, round 3

Test setup: backend on :8100 with a separate test DB (deleted afterwards), UI on :5180, headless Chrome. Only my own PIDs were stopped. pytest: **139 passed**. Headless check of the 3 personas: slider, Trust Charter, max-tenure warning and the Risk back-test chart all work, with **0 console errors**.

## Verified
- **Same total everywhere:** Ramesh at Hero ₹63,151.69 (KFS = card); Priya at Aditya Birla ₹69,663.76 (sim = KFS = card).
- **Cost comparison is fair now:** Fixed is charged interest for its actual replay days (Ramesh 92 days, interest equal to Flex, so the interest difference is ₹0; Priya 101 vs 96 days, Flex −₹242.90). Bounce charges avoided are shown separately. A bank-buffer sensitivity row (0 bounces) is honest about the case where Flex costs more.
- **Stress metric is now the same test for both plans and Flex can fail it:** Ramesh 9 vs 8, Priya 3 vs 0. This is honest; Ramesh's small gap is shown as it is.
- **KFS:** slow, expected and worst-case scenarios with all-in APR, a carry-trigger clause, a repayment schedule annex, the backup-mandate disclosure and the T+1 basis.
- **Collections:** RBAC is enforced (MERCHANT gets 403). Running Priya's collections inserts 26 batches; a re-run gives 0 inserted and 26 duplicates ignored (idempotent). Rows carry net settlement, deduction, carry-forward and outstanding balance.
- **Calibration:** applies a 20% sales haircut and passes; there is an out-of-sample check and a bootstrap expected loss.

## Remaining issues
1. **The out-of-sample result contradicts the expected loss.** Priya's out-of-sample test (calibrate on days 1–60, replay on days 61–90 at 7.5%) runs to 210 days: it misses by 118 days and hits the max tenure. Yet the 200-path bootstrap reports expected loss ₹0 and P(residual at 180 days) = 0. The bootstrap resamples the same 90 days, so it cannot see a regime shift. A risk head would distrust "EL = 0". Fix: include regime/seasonal shocks in the bootstrap (e.g. resample from the slowest 30 days), or floor EL with the out-of-sample outcome, and state that EL is in-sample. (flex_edi_engine risk block)
2. **The worst-case all-in APR is lower than the expected one** (Ramesh 24.22% vs 27.86%, Priya 31.91% vs 36.25%), because the fee is spread over more days. The maths is right, but a merchant would read "worst case = cheaper". Lead with the total payable and add a one-line explanation, or show the interest-only rate next to it.
3. **Thin margin for Ramesh on the fair metric** (9 vs 8 stress days): the demo story should rest on Priya. Fine as is; just don't overclaim on Ramesh in the pitch.
4. **Real-life gaps that remain (now documented in HANDOVER section 8, acceptable for a prototype):**
   - no live payment-aggregator split or escrow integration;
   - no evidence of chargeback netting after a deduction;
   - the diversion alert is heuristic and untested against real multi-QR data;
   - the backup mandate is only a trigger, with no UPI-Autopay mandate lifecycle.
5. The Merchant headline card prices Hero (20.84%) while the slider prices Aditya Birla (22.84%). Both are now named, but switching lenders in the slider would remove the remaining friction.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 23 | Consistent totals, fair interest basis, verified conversion. The APR scenario ordering is counter-intuitive. |
| Problem-statement fit | 25 | 23 | Honest cost and stress comparisons, Trust Charter with proofs, scenario KFS. |
| Robustness and security | 15 | 13 | RBAC, idempotent ledger, 422s, data hygiene. The real PA/mandate integration is out of scope. |
| UX and demo value | 20 | 18 | Clear and honestly labelled, 0 console errors. A dense panel; the lender mismatch between card and slider remains. |
| Code quality and tests | 15 | 13 | 60 F3 tests, gates green. EL validation is in-sample only. |
| **Total** | **100** | **90** | |

## Prioritised fix list
1. Make the bootstrap expected loss stress regime shifts or reconcile it with the out-of-sample miss. Show Priya's out-of-sample failure next to EL in the Risk view, labelled as in-sample.
2. KFS scenarios: put total payable first and explain why the all-in APR falls as the tenure gets longer.
3. Let the slider pick the lender, or price it at the headline lender.
4. Production: a PA split/escrow integration, chargeback netting tests, and validation of the diversion alert on real multi-QR data (roadmap).
