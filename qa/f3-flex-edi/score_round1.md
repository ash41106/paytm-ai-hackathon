# F3 Flex-EDI vs Fixed-EDI: tester score, round 1

Test setup: backend on :8100 with PULSE_DB_PATH=backend/test_f3.db (deleted afterwards), UI on :5180, headless Chrome. All 3 personas checked. pytest: 79 passed. The demo on :8000 and :5173 was not touched.

## Independent recomputation (from the API's `daily` rows)
| Persona | P / APR | EDI (90d) | Fixed bounces | Flex shortfall | Stress F/X | Flex avg/day | Flex exp. days, interest | Fixed interest (90d) |
|---|---|---|---|---|---|---|---|---|
| Ramesh | 60,000 / 22.84 | 704.21 | 1 (OK) | 0 (OK) | 1/0 (OK) | **710.03** | 89 d, 3,341.52 | 3,379.07 (+236 fee) |
| Priya | 65,000 / 27.28 | 770.80 | 7 (OK) | 0 (OK) | 10/5 (OK) | 373.48 | 89 d, 4,323.69 | 4,372.27 (+1,652) |
| Vikram (hypothetical) | 50,000 / 41.88 | 612.93 | 1 (OK) | 0 (OK) | 3/0 (OK) | 679.29 | 83 d, 4,761.70 | 5,163.29 |

What checks out: the ₹236 fee (200 × 1.18), the bounce counts, the stress days, flex_paid_30d, the zero-sales rule (₹0 deducted) and the survival uplift ((10−5)/30 = 16.7%). Validation also works: flex_pct must be 5 to 15, principal must be above 0 and at most 5 lakh, APR and tenure are checked, unknown fields return 422, and calls without consent return 403.

**Fairness verdict:** principal and APR are the same in both plans, and Flex charges interest only on the days actually used. So Flex is **not** secretly more expensive. For Ramesh, Flex costs ₹3,342 against ₹3,615 for Fixed (interest plus the bounce fee). Carry-over item (Ramesh pays ₹710/day on Flex vs ₹704/day on Fixed): **still true and still not explained in the UI.** The higher daily amount means he finishes 1 day sooner, but a merchant only sees "Flex costs more per day". That hurts trust.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 17 | The core maths is right. The engine is internally inconsistent: the Flex balance starts from the 90-day amount due, the tenure loop stops at 180 days and reports a loan as "repaid" when it is not, cap < floor is accepted, and Fixed and Flex days-to-repay use different methods. |
| Problem-statement fit | 25 | 19 | Pay-as-you-earn with ₹0 on zero-sales days fits "credit merchants trust" well. But there is no Trust Charter, Ramesh's default costs more per day, and "survival uplift" overclaims. |
| Robustness and security | 15 | 11 | Good Pydantic bounds, consent gate and strict models. No cap ≥ floor check. The UI swallows slider errors. Vikram (fraud-flagged) gets a hypothetical sim at 41.88% APR, outside the API's own 10–36% bounds. |
| UX and demo value | 20 | 14 | The slider updates live (Ramesh 13% → 6%: 89 → 180 days, ₹3,342 → ₹6,758; Priya 89 → 128 days). The chart renders for all 3 personas with 0 console errors. But the deduction lines are squashed near ₹0 by ₹10k settlement bars, there is no label saying "back-test on your past 30 days", no cost comparison, and 180 = max is shown as "~180 days". |
| Code quality and tests | 15 | 9 | The engine is readable and typed. There is no dedicated F3 test file: only 3 tests in test_underwriting.py (357, 373, 383). Nothing covers zero-sales days, cap/floor, the shortfall rule, the 180-day cap, the fully-repaid-in-30-days case or the endpoint's 422 errors. |
| **Total** | **100** | **70** | |

## Prioritised fix list
1. **backend/flex_edi_engine.py:71** `flex_out = due` uses the 90-day amount (Ramesh ₹63,379.07), while the tenure block and the KFS say ₹63,341.52. Start `flex_out` at `flex_due`, and report both totals side by side (`fixed_total_cost = due + penalties`, `flex_total_cost = flex_due`) so the "Flex is cheaper overall" claim is explicit.
2. **flex_edi_engine.py:40-46** when `t` reaches MAX_TENURE_DAYS (Ramesh at 5–6% gives 180 days), the loan is not repaid yet: the leftover balance converts to a fixed EDI over 30 more days, and that interest is not priced. Return a flag such as `hits_max: true` and the leftover balance, price days = 180 + CONVERT_DAYS, and have the UI (MerchantView.tsx:76) show a warning instead of "~180 days".
3. **Carry-over / MerchantView.tsx:75-82 and :189** Ramesh's default ₹710/day is above the ₹704 EDI. Either calibrate the default so the average deduction stays at or below the EDI (e.g. take the smallest % with tenure ≤ 90 days *and* average deduction ≤ EDI), or show "₹6/day more, but ₹273 cheaper in total and done 1 day sooner".
4. **flex_edi_engine.py:28,88** on a day with 0 < sales < floor, the deduction is `min(cash, floor)`, which takes **100%** of that day's sales (e.g. ₹100 of ₹100). That contradicts "on a slow day you pay less". Limit it to flex_pct × cash, or carry the shortfall forward, and say so in the KFS.
5. **backend/main.py:60-67** there is no check that cap ≥ floor. With floor 1000 and cap 500 the request is accepted and the floor is silently ignored. Add a `model_validator` that returns 422.
6. **flex_edi_engine.py:110** `fixed_days = tenure + fb` counts bounces from the last 30 days only, while Flex days come from the full 90-day replay. This is not like for like. Use the same 90-day window for both. The Fixed model (lines 77-80: a bounce whenever the day's settlement is below the EDI) also ignores the bank balance a NACH debit draws on, which biases the result against Fixed. Say so in the chart footnote.
7. **RiskUnderwriterView.tsx:177-199** label the chart as "Back-test on this merchant's last 30 days of settlements (in-sample, same data used to calibrate)". Put deductions on their own axis or a cumulative-outstanding panel, and add total cost Fixed vs Flex. Rename "+X% survival" (line 178) to "stress-day reduction", because no survival is modelled.
8. **No Trust Charter anywhere** (grep finds none). Add a 4-point card to MerchantView and the KFS: ₹0 on zero-sales days, a daily cap of ₹2,000, no hidden fees, no penal interest or compounding, and free prepayment. Every item must match KFS fields (kfs_engine.py:96-104).
9. **MerchantView.tsx:28** `.catch(() => undefined)` fails silently. Show a stale or error state. Also, the slider uses the underwriting APR (22.84) while the cheapest lender (Hero, 20.84%) shows 88 days and ₹3,015. State which lender the slider prices.
10. **main.py:121 / :199** a fraud-flagged merchant (Vikram) is simulated at 41.88% APR, which is outside the API's 10–36 bounds. Clamp it, or hide the comparison for rejected merchants.
11. **Tests**: add `backend/tests/test_flex_edi.py` covering the ₹236 constant, zero-sales days (₹0), a sub-floor day, cap < floor (422), all-zero settlements (no crash, tenure = 180 and hits_max), a ₹1,000 loan repaid within 30 days (outstanding 0 and then no more deductions; this works today), flex_pct 4.9 and 15.1 (422), and the invariant `flex_out[0] + ded[0] == expected_total_repayable`.
