# F6 Forecast and proactive offer: tester score, round 2

Test setup: TestClient and backend :8100, UI :5180 in headless Chrome. Test DBs were deleted and only my own PIDs were stopped. pytest: **191 passed** (19 in test_forecast.py). In the UI, the offer card shows only for Priya; Ramesh and Vikram have none; "credit line" appears nowhere. **0 console errors.**

## Round-1 items, re-verified
| Item | Status |
|---|---|
| Manufactured crunch | **Closed.** Ramesh now has no crunch: his balance path never drops below ₹9.5k against his committed weekly payments of ₹21.9k and ₹8.75k. |
| Bands | **Closed.** Empirical P10–P90 from 11 rolling origins; coverage 79% for all three personas; WAPE shown (Ramesh 12.8%, Priya 109.5%, Vikram 68.8%). |
| Festivals | Present: Christmas and New Year in the horizon; Priya's uplift is 1.5 (at the clamp) and bands are widened ×1.5. |
| Wording and right-sizing | "Pre-approved working-capital loan with Flex-EDI". The amount comes from the gap; suppression reasons work (NO_CRUNCH, NOT_ELIGIBLE). |
| Nudge consent and timing | A separate `CREDIT_OFFER_NUDGE` consent; without it the nudge is in-app only. Sent T−2 at 10:00 IST, with quiet hours, a 1-per-14-days cap and an audit row. |
| Cold start, outage days, tests | Present. |

## Is Priya's ₹60,000 really sized to her gap?
**Mechanically yes, but the size is driven by an extreme quantile, so it lands almost on her limit (₹65k).**
- Committed payments are 2 × ₹31,400 (weekly restock on 22 and 29 Dec) = ₹62,800. Opening cash proxy is ₹8,192; the 2-day buffer is ₹13,152.
- P20 sales over 14 days come to about **₹9.5k**, because her backtest P20 ratio is **0.248**: the cautious case assumes she sells a quarter of the point forecast. With the point forecast (~₹38k over 14 days), the gap would be about **₹30k**, half the offer.
- So the gap (₹59,900, rounded up to ₹60,000) is correct for the formula. But it is a 14-day need, funded with an 82-day loan at a 36% all-in APR. A risk head would ask why a two-week inventory bridge is lent for close to three months.

## Remaining issues
1. **The amount is very sensitive to the P20 ratio for volatile merchants** (forecast_engine.py:145-157). With WAPE above 100%, P20 is close to zero sales, so the gap becomes "all the committed payments" and the offer saturates at the limit. Fix: show the gap range (point vs P20, ₹30k–₹60k) and offer the point-forecast amount with an option to go up to P20. Alternatively, cap the offer at the gap to the first committed payment, plus a top-up nearer the second.
2. **Tenure does not match the need.** An 82-day Flex loan for a gap of 14 days or less. For a crunch bridge, offer a short ticket (e.g. 30 days) or state that prepayment is free and suggest repaying after the festive sales. The engine supports prepayment; the offer copy should say so.
3. **The opening-cash proxy is the last 7 days of net UPI inflow**, which assumes none of it was spent. For Vikram it adds about ₹20k of assumed cash. This is disclosed in `cash_model.note`, but the merchant UI does not show it. Either ask the merchant for their bank balance (account-aggregator consent) or state the assumption on the offer card.
4. **The delivery flags look contradictory.** `send_time_ist` is 10:00 while `deferred_for_quiet_hours` is true; 10:00 is outside the quiet hours. Clarify which of the two is the actual send time.
5. **Priya's festival uplift is applied at the 1.5 clamp, yet P20 is still ×0.248**, and the bands are widened in festival windows. Christmas and New Year matter little for an electronics shop in Jaipur compared with Diwali or Dhanteras; it would help to show which festivals drive the uplift and on what history.

## Real-life readiness
- **Good:** committed outflows learned from real payee cadence, calibrated quantiles, cold-start handling, outage-aware, separate marketing consent, quiet hours, frequency cap, audit trail.
- **Gaps:**
  - a bank-balance blind spot (account-aggregator integration needed);
  - over-sizing for volatile merchants;
  - long tenure for short needs;
  - no measure of nudge outcomes (take-up, crunch realised or not) to tune precision.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 21 | A sound cash model and calibrated bands. The size saturates because of P20 on volatile merchants. |
| Problem-statement fit | 25 | 21 | Genuinely "the right moment". The amount and tenure are not yet tailored to the bridge need. |
| Robustness and security | 15 | 13 | Consent purpose, quiet hours, cap, audit, RBAC on the backtest and schedule endpoints. |
| UX and demo value | 20 | 16 | Clear offer and accuracy line. The cash assumption is hidden from the merchant; the flags are confusing. |
| Code quality and tests | 15 | 13 | A new engine with 19 tests. |
| **Total** | **100** | **84** | |

## Prioritised fix list
1. **forecast_engine offer_plan:** compute `gap_point` and `gap_p20`. Offer `gap_point`, rounded up, with "up to ₹gap_p20 if sales stay slow"; show both on the card. Add a test that Priya's offer is below her limit unless both gaps exceed it.
2. Offer a bridge tenure (or a suggested prepay date after the crunch window), plus copy saying "repay early free, interest only for the days used".
3. Show the opening-cash assumption on the offer card. Add an optional "enter your bank balance" or account-aggregator stub that recomputes the gap.
4. Make the `delivery` fields consistent (`scheduled_at` as a single ISO timestamp).
5. Measure outcomes: log the nudge → take-up → whether the crunch happened, as a precision metric for the Risk view.
