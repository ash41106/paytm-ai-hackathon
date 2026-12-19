# F9 Credit Limit Ladder: tester score, round 2

Test setup: TestClient with `PULSE_DEMO_DATE=2026-12-19` on a temporary DB (deleted afterwards), after running the modelled collections for each persona. pytest: **245 passed**. The developer reports a fresh-DB headless run with 0 console errors; I did not re-run the UI this round.

## Results
| Persona | Status | Rungs | Notes |
|---|---|---|---|
| Ramesh | ACTIVE, streak 3 weeks (87% / 103% / 106% / 104% of expected) | Entry, Trusted, Proven and Anchor are **all ₹60,000** | Capped by 38% × the conservative basis of ₹1.66 lakh per month. The headline honestly says no step-up is available yet. |
| Priya | **DOWNGRADED** | All rungs ₹65,000 | Reasons: 2+ missed weeks, crunch forecast, sales 59% below average, missed week in the last 2 |
| Vikram | Not eligible | — | |

Round-1 items 1, 2, 4, 5, 6 and 7 are **fixed**: Priya no longer steps up, the band and run-rate caps hold, seasonal growth is ignored, there is a CFO-plan gate, the downgrade applies to the next draw only, and there are tests.

## New issues introduced by the fixes
1. **The ladder punishes merchants for using Flex as designed.** Priya's weeks run at 35–54% of the "expected weekly repayment", which is the average Flex deduction × 7, an average that includes her peak season. In the off-season, Flex *deliberately* takes less (carry-forward, "no penalty": F3 Trust Charter). The ladder now counts those weeks as **missed** and **downgrades** her. That contradicts the Trust Charter: the merchant is told slow-week shortfalls carry no penalty, then loses a rung for them. Fix: judge the week against the expected deduction for *that week's actual sales* (flex% × sales, plus any catch-up owed). A week is missed only if collected < due-given-sales, for example from a diverted QR or a failed split. Pause, do not downgrade, for low sales.
2. **The status says "Stepped down one rung" while she is already at Entry** (rung 0, ₹65k). There is nothing to step down from, so the message is wrong. When already at Entry, show "Paused", not a downgrade.
3. **No visible step-up in the demo.** Every rung equals the current limit for both approved personas (Ramesh capped, Priya paused). That is honest, but judges never see the ladder work. Add a demo or what-if view ("if your sales return to ₹X / your score reaches 720") so the mechanism is visible without overriding policy.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 20 | Caps and pause rules are now sound; the weekly expectation basis is wrong and the downgrade message is wrong at Entry. |
| Problem-statement fit | 25 | 20 | Penalising Flex shortfalls breaks the trust promise that is the core of the product. |
| Robustness and security | 15 | 13 | RBAC, consent and the conservative caps are fine. |
| UX and demo value | 20 | 15 | Every rung shows the same amount; the "stepped down" copy at Entry is confusing. |
| Code quality and tests | 15 | 13 | Good coverage; no test for the off-season-shortfall case. |
| **Total** | **100** | **81** | |

## Fix list
1. **Weekly judgement:** due = Σ over the week's days of the F3 `flex_step` for that day's actual sales (including catch-up). Missed = collected < 90% of due. Low sales means PAUSE, never DOWNGRADE. Add a test that Priya's off-season weeks are on time (not missed) yet the ladder is paused.
2. At Entry, report status PAUSED (no "stepped down") and keep the reason list.
3. A what-if panel in LadderCard: "with ₹X monthly sales and score ≥ Y: Trusted ₹A, Proven ₹B", computed by the same engine, without changing the actual offer.
