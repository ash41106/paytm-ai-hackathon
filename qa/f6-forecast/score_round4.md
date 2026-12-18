# F6 Forecast and proactive offer: tester score, round 4 (Bridge redesign)

Test setup: TestClient on a temporary DB (deleted afterwards). The date rolled over to 19 Dec, so exact values differ from the dev log; I judged the logic. pytest: **195 passed**. The developer's headless run reports 0 console errors. My own UI run in round 3 (same card component, now with Bridge fields) also showed 0 errors; I did not re-run the UI this round.

## Verified
| Check | Result |
|---|---|
| Bridge offer for Priya | SMFG, ₹36,000 (the expected gap rounded up, no inflation), upper option ₹58,000, **fee ₹0, all-in APR 25.78% = nominal**, 17 days, repay by 2027-01-05, interest if held to the end ₹432.26 |
| Bridge KFS | Same numbers. Scenarios: "window 17 days, ₹36,432.26" and "balance continues on Flex, 43 days, ₹37,093.35", both at 25.78%. Cooling-off ends 22 Dec, first deduction 23 Dec. |
| Bounds | Amount 60k or 61k (above the upper option) returns 422; ₹5k returns 200; the wrong lender returns 409; Ramesh (no crunch) returns 409 |
| Accept with `product: bridge` | 200, sanctioned ₹36,000. The re-analyze suppresses the offer with ACTIVE_LOAN |
| Opening cash ₹2,00,000 | NO_CRUNCH, no offer |
| Never an offer without a lender | Holds in every override I tried |

Round-3 issues 1–3 are **closed**: the bridge path's APR is now the true all-in APR because the fee is zero; there is no principal inflation; and no lender-less offers.

## Remaining issues
1. **The gap is not monotone in opening cash.** Opening cash ₹0 gives an offer of ₹44,000; ₹30,000 gives **₹14,000**; ₹50,000 gives **₹16,000**. More cash should never mean a larger need. Probably the low point or the buffer window shifts with the opening balance; it needs a fix and a property test (the gap must not increase as opening cash increases).
2. **The "bridge" mostly rolls into Flex.** At 8.5% of Priya's off-season sales (~₹2–3k/day), only about ₹4–5k is repaid in the 17-day window. The KFS correctly shows that the balance continues on Flex for 43 more days (60 days in total), but the card headline ("repay by 2027-01-05") implies a 17-day loan. Show "expected: ~₹4.5k repaid by 5 Jan from sales; the rest continues on Flex, ~60 days in total, unless you prepay".
3. **Fee-free rollover economics.** The bridge-then-Flex path is effectively a fee-free Flex loan. That is good for the merchant but must be the lender's choice. The lender terms are simulated, so state "fee waived by lender for crunch bridges (simulated)" in the KFS. Production also needs a limit on how often a merchant can use a bridge (e.g. ≤ 1 per 30 days), otherwise it becomes the default way to avoid the fee.
4. The dates shift with the system clock (the demo runs off `date.today()`), so HANDOVER figures go stale daily. Pinning a demo "as-of" date (env var) would keep the 3-minute demo stable.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 22 | Consistent pricing and KFS. Gap not monotone in opening cash. |
| Problem-statement fit | 25 | 23 | A right-sized, fee-free, short crunch product, which is exactly "credit at the right moment". |
| Robustness and security | 15 | 13 | Bounds, 409/422, consent, active-loan suppression. No bridge frequency limit. |
| UX and demo value | 20 | 17 | Clear card and KFS. The headline overstates how quickly it is repaid; the demo values move with the date. |
| Code quality and tests | 15 | 13 | Good coverage of the new paths; missing the monotonicity property test. |
| **Total** | **100** | **88** | |

## Fix list
1. **forecast_engine:** make the gap monotone non-increasing in opening cash (compute the low point on the full balance path for the given opening cash, with a buffer independent of it). Add a property test over 0…₹2 lakh.
2. **Card headline:** show the expected repayment from sales within the window and the expected total days if not prepaid (both are available from the Flex replay).
3. Add a bridge frequency limit (≤ 1 per 30 days) and a "fee waived by lender (simulated)" note in the KFS.
4. Optional: a `PULSE_ASOF_DATE` env var so demo numbers stay fixed.
