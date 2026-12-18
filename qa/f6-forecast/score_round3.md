# F6 Forecast and proactive offer: tester score, round 3

Test setup: TestClient and backend :8100, UI :5180 in headless Chrome. Test DBs were deleted and only my own PIDs were stopped. pytest: **193 passed** (22 in test_forecast.py). **0 console errors.**

## UI check (Expected / Slow toggle)
| Step | Result |
|---|---|
| Ramesh / Vikram | No offer card (correct) |
| Priya, default "Expected need" | "View KFS for ₹42,000" opens a KFS with principal ₹42,000, APR within 36% |
| Toggle "If sales stay slow" | "View KFS for ₹60,000" opens a KFS with principal ₹60,000, APR within 36% |
| Enter bank balance ₹50,000 and Recalculate | The "View KFS" button disappears (see issue 3) |
| Balance ₹2,00,000 (API) | No crunch, no offer. Opening cash −1 or 10⁸ returns 422; revoked consent returns 403. |

## Findings
1. **The bridge advice breaks the APR cap the offer is built around.** The card recommends: "Repay early, free, by 2027-01-05 (~18 days)". On that path the cost is interest ₹533.96 plus fee ₹1,115.10 on ₹42,000 for 18 days, an all-in APR of about **79.6%**, more than twice the 36% cap. The cap is satisfied only on the 96-day path. That is misleading cost disclosure: the KFS APR (computed on 96 days) does not represent the path the product itself recommends. Fix: show the all-in APR for the bridge path on the card, and either waive or pro-rate the fee for an early bridge repayment, or do not recommend early repayment when it pushes the APR above the cap.
2. **The loan is upsized to satisfy the APR cap.** The expected need is ₹36,000, but the offer is ₹42,000 "the smallest amount that keeps the all-in APR within 36% with a fixed fee". Lending more than the need to dilute a fixed fee conflicts with responsible-lending and suitability expectations (RBI Fair Practices Code, DLD 2025), and a compliance officer would reject it. Lending ₹36k with a fee the lender scales down for small tickets, or offering ₹36k at the lender's own lower rate, is acceptable; inflating the principal is not.
3. **An offer is returned with no lender.** With opening cash ₹50,000 the API returns `offer` with `amount_inr` 19,000, `lender_id: null` and `show_offer: true`. The UI then hides the KFS button but still shows a card that cannot be acted on. If no compliant lender exists, it should be suppressed with NO_COMPLIANT_PRICING (the round-2 rule), so the API and UI agree.
4. **"In about 96 days" at Flex 5% for an 18-day need.** The lower Flex % chosen for cap compliance stretches the loan further from the bridge use case. It is consistent with finding 2: cap compliance is being bought by changing the product shape rather than the price.
5. Delivery: `scheduled_at` is now a single timestamp and `quiet_hours_now` is reported separately. **Closed.**
6. Outcome logging (take-up, crunch precision) is in place. **Closed.**

## Real-life readiness
The forecasting core (committed outflows, calibrated quantiles, cold start, bank-balance override with consent) is credible. The pricing interplay (fixed fee × short need × APR cap) is the remaining real-world problem, and the current workaround (upsizing and stretching) is the one approach a regulator would object to. The real fix is fee scaling by ticket and tenure, set by the lender (e.g. a fee of the lesser of 2% or ₹X for loans under 30 days), or a dedicated short bridge product.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 20 | Sizing and toggle work. The bridge-path APR is not disclosed (~80%), and an offer with a null lender is returned. |
| Problem-statement fit | 25 | 21 | Strong "right moment" story. The upsized amount contradicts "right-sized". |
| Robustness and security | 15 | 13 | Validation (422s), consent on the override, idempotent nudges, outcome logging. |
| UX and demo value | 20 | 17 | The toggle, bank-balance recalculation and bridge text demo well. A card with no actionable button after recalculating. |
| Code quality and tests | 15 | 13 | 22 tests, but none for the bridge-path APR or the null-lender case. |
| **Total** | **100** | **84** | Unchanged from round 2: the round-2 items are fixed, but the fixes introduced issues 1–3. |

## Prioritised fix list
1. **ProactiveOfferCard and forecast_engine offer_plan:** compute and show the bridge-path all-in APR. Do not recommend early repayment unless the fee is pro-rated or waived for it, or the bridge APR stays within the cap.
2. **Remove the principal step-up for cap compliance.** Offer the expected need; if the fixed fee breaches the cap, use the lender's small-ticket fee schedule (lender-defined) or suppress with NO_COMPLIANT_PRICING and explain why.
3. **API:** never return `offer` with `lender_id: null`. Set `show_offer: false` with reason NO_COMPLIANT_PRICING. Add a test with an opening-cash override of ₹50,000.
4. Tests: bridge-path APR ≤ cap (or disclosed), no upsizing above `gap_point` rounded up to ₹1,000, and the null-lender case.
