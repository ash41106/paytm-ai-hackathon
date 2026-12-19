# F9 Credit Limit Ladder: tester score, round 3

Test setup: TestClient with `PULSE_DEMO_DATE=2026-12-19` on a temporary DB (deleted afterwards), after running the modelled collections. pytest: **247 passed**. The developer reports a fresh-DB headless run including the what-if sliders, with 0 console errors; I did not re-run the UI this round.

## Results
| Check | Result |
|---|---|
| Priya's weeks | due ₹1,806–₹2,720 per week (based on her actual sales); all **100% / on time**. Status **PAUSED** (crunch, sales 59% below average). Headline: "Paused; progress saved (4 on-time week(s) kept). Why: …". There is no downgrade and no "stepped down". |
| Ramesh | ACTIVE, 4 on-time weeks, every rung capped at ₹60k, with the honest "no step-up yet" headline |
| What-if | Ramesh at ₹2.5 lakh/month and score 800: Trusted ₹95,000, labelled "WHAT-IF (illustrative): your actual limit and offers are unchanged". The real offer stays ₹60k. Validation: negative or huge sales and a missing score return 422. Priya calling Ramesh's what-if gets 403; no token gets 401. |

All three round-2 issues are **fixed**. The ladder now keeps the Trust Charter promise (slow weeks are never "missed"), pauses during a downturn instead of punishing, only downgrades on real failures (deduction failure, bureau DPD, confirmed diversion), and makes the mechanism visible through a clearly labelled what-if.

## Remaining (minor)
1. In the modelled ledger, collected always equals due (both come from the same `flex_step`), so "on time" is 100% by construction in the demo. That is fine for a prototype, but say so on the card ("modelled collections"). Real on-time evidence will come from PA split results.
2. The what-if needs both `monthly_sales` and `score`. Defaulting `score` to the current score would make the API friendlier (the UI already sends both).

## Real-life readiness
A risk head would accept this policy: band-bounded, run-rate based, a CFO-plan economics gate, pause before downgrade, and downgrades applied to the next draw only. A merchant would trust it: transparent criteria, progress kept while paused, no penalty for slow weeks.

## Scores
| Criterion | Pts | Score |
|---|---|---|
| Correctness | 25 | 23 |
| Problem-statement fit | 25 | 23 |
| Robustness and security | 15 | 14 |
| UX and demo value | 20 | 18 |
| Code quality and tests | 15 | 14 |
| **Total** | **100** | **92** |
