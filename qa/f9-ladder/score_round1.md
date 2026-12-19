# F9 Credit Limit Ladder: tester score, round 1

Scope: backend/ladder_engine.py, `GET /api/merchant/{id}/ladder`, `GET /api/risk/ladder-policy`, LadderCard and the Risk policy table.

Test setup: TestClient with `PULSE_DEMO_DATE=2026-12-19` on a temporary DB (deleted afterwards). pytest: **242 passed**. The developer reports a clean headless run (0 console errors); I did not re-run the UI this round. RBAC works: Ramesh reading Priya's ladder gets 403, and a merchant reading the policy table gets 403.

## Priya probe
| | Value |
|---|---|
| Base limit | ₹65,000 (640+ band, 24% of the 90-day average monthly GMV of ₹2.80 lakh) |
| **UPI sales growth, last 30 vs prior 30 days** | **−77.3%** |
| Forecast crunch | ₹57,600 within 14 days |
| F3 out-of-sample | the Flex calibrated on days 1–60 does not repay on days 61–90 (210 days) |
| Ladder before collections | Entry ₹65k; next: Trusted ₹70k (needs 4 on-time weeks) |
| **After the modelled collections run** | **Trusted reached (₹70k).** The headline is "4 more weeks + growth ≥ 0% → ₹80,000 (Proven)" |

## Would a risk head allow step-ups for Priya? **No.**
1. **The step-up comes during a 77% sales collapse.** The Trusted rung has no sales-trend check, and the freeze fires only when the crunch exceeds the limit (₹57.6k < ₹65k). So the ladder raises exposure exactly when her repayment capacity has fallen and a cash crunch is forecast. Any credit policy would freeze limit increases on a sharp run-rate decline, and on an active crunch of any size (the crunch is *the* early-warning signal F6 built).
2. **The cap uses the 90-day average GMV, which includes her peak season.** 38% of ₹2.80 lakh allows ₹1.06 lakh, while her current monthly run-rate is about ₹64k (77% down on the prior 30 days). Caps should use the lower of the average and the recent run-rate (or a seasonally adjusted value).
3. **The cap is the top band (38%) regardless of score band.** Priya's 640+ band allows 24%; Trusted and Proven (₹70k, ₹80k) exceed her band's policy share. This is the issue F5 round 1 fixed for lenders ("never above the policy limit"), reintroduced through the ladder. Rungs should be capped at the merchant's *own* band share until the score itself moves up a band.
4. **"On-time" is nearly automatic under Flex.** A Flex deduction cannot be late. A zero-sales day takes ₹0, and the carry-forward absorbs shortfalls. The on-time criteria (money collected, no mandate trigger, carry ≤ 2× the trigger) are therefore weak behavioural evidence. Better signals: repayment *progress* versus the expected schedule (outstanding versus plan), and the carry balance trend.
5. **Growth is measured over 30 days.** That makes it a seasonality detector, not growth. Use year-on-year (where history allows) or a seasonally adjusted trend; otherwise seasonal merchants pass Proven in-season automatically and fail it off-season.
6. **The economics gate uses the F8 base case** (net ≥ 0 at that ticket), which is itself thin; at the CFO plan it is negative (F8). A limit increase should require a positive margin at the CFO-plan PD.

## Would merchants trust and keep using it? Mostly yes, with one caveat
- The transparent rungs, exact criteria with progress bars, and explicit freeze and downgrade rules are a strong retention and trust mechanic (well suited to "trust and keep using").
- But offering *more* credit while a merchant's sales are collapsing is the opposite of the F3/F6 trust story. The merchant would see it later as having been over-lent. The ladder should communicate "paused while sales recover; your progress is saved".
- Downgrades of one rung after 2 missed weeks are fair and explained. A downgrade must not reduce a drawn balance; it should apply to the next loan only (state this).

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 16 | Rung maths and caps behave as coded, but the caps use the wrong basis (top band, average GMV) and there is no trend freeze. |
| Problem-statement fit | 25 | 20 | The trust and retention mechanic fits well; increasing limits into a downturn undermines it. |
| Robustness and security | 15 | 12 | RBAC, consent and tests are fine; weak behavioural signal. |
| UX and demo value | 20 | 17 | A clear stepper and criteria; Priya's demo shows a step-up that a judge with a risk background would question. |
| Code quality and tests | 15 | 13 | 12 tests; none for a declining merchant or the band cap. |
| **Total** | **100** | **78** | |

## Prioritised fix list
1. **Freeze:** any forecast crunch (not only one larger than the limit), and a run-rate decline of more than 20% (last 30 days vs the 90-day average, or seasonally adjusted). Show "Paused while sales recover; progress saved". Test that Priya is frozen.
2. **Cap basis:** min(band share of the *merchant's own score band*, 38%) × min(90-day average, recent 30-day run-rate × seasonal factor). Rungs never exceed the merchant's own band share until the score moves up.
3. **Behaviour signal:** "on time" means repayment progress within X% of the expected schedule (from the F3 plan) and a carry-forward balance trend that is not rising, rather than "money collected".
4. **Growth:** year-on-year or seasonally adjusted; otherwise drop growth as a criterion for seasonal merchants and use the score band.
5. **Economics gate:** a positive net at the F8 CFO-plan PD (×3), not the base case.
6. State that a downgrade applies to the next loan, never to the drawn balance.
7. Tests: a declining merchant is frozen, rungs stay within the band cap, the run-rate cap applies, and seasonal growth does not pass Proven.
