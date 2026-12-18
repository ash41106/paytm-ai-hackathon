# F6 Forecast and proactive offer: tester score, round 5

Test setup: TestClient with `PULSE_DEMO_DATE=2026-12-19` and a temporary DB (deleted afterwards). pytest with the demo date: **200 passed**. The developer's headless run reports 0 console errors; I did not re-run the UI this round.

## Verified
| Check | Result |
|---|---|
| Monotonicity | I swept opening cash from ₹0 to ₹2 lakh in **₹2,500 steps** on Priya: **0 violations** in either the default or the upper amount. ₹0 → (44k, 65k), ₹30k → (14k, 36k), ₹50k → (0, 16k) slow-only, ₹60k+ → no crunch. |
| Honest headline | "about ₹5,568 is repaid from your sales by 2027-01-05; the rest continues on Flex-EDI (~43 days in total) unless you prepay, free. No fee." My recompute: ₹36,000 × 25.78% × 43/365 = ₹1,093.35, which matches the KFS scenario total of ₹37,093.35. |
| Fee note | "₹0: waived by the lender for crunch bridges (simulated lender terms); at most one bridge per 90 days" |
| Frequency limit | Accepting a Bridge suppresses the offer. After a RISK_OFFICER reset (cancel), the offer is available again: by design, cancelled Bridges do not count. |
| Demo date | The numbers are stable under `PULSE_DEMO_DATE` (₹36,000 / ₹58,000 / 17 days / repay by 5 Jan). |

All round-4 items are closed.

## Remaining (minor)
1. The Bridge KFS scenario label "balance continues on Flex-EDI (expected), 43 days" reads as 43 *additional* days; it is 43 days in total. Label it "43 days in total (17 in the window + 26 on Flex)".
2. The "slow_only" mode (default ₹0, upper only) is correct, but the card should say "No loan needed on expected sales" prominently, to avoid an offer that reads as ₹0.
3. Real-life gaps that are documented, not coded: account-aggregator bank balance, measured nudge precision over time, and the cohort prior for cold-start merchants.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 24 | Monotone, consistent card, KFS and maths. |
| Problem-statement fit | 25 | 23 | A right-sized, fee-free, honestly described crunch bridge at the right moment. |
| Robustness and security | 15 | 14 | Frequency limit, unique sanction ids, bounds, consent. |
| UX and demo value | 20 | 18 | Honest headline; demo date pinned. Minor label ambiguity. |
| Code quality and tests | 15 | 14 | Property test, 200 tests green. |
| **Total** | **100** | **93** | |

## Fix list (polish)
1. Bridge KFS scenario label: show the total days and the split.
2. Slow-only card copy: "Your expected sales cover the payments: no loan needed. Standby bridge of up to ₹X if sales stay slow."
