# F4 Fraud graph: tester score, round 2

Test setup: backend on :8100 with a separate test DB (deleted afterwards), UI on :5180, headless Chrome. Only my own PIDs were stopped. pytest: **151 passed** (12 in test_fraud_graph.py). The Risk view rendered for all 3 personas with **0 console errors**. The fraud panel shows a BLOCK 82/100 badge, a data-scope banner, reason codes FG01–FG04, the governance line, and "loop counterparty (unverified)".

## Independent probes (`analyze_transactions` on modified data)
| Case | Score | Decision | Notes |
|---|---|---|---|
| Ramesh / Priya | 0.0 / 0.5 | CLEAR | |
| Vikram | 82.0 | BLOCK | 4 distinct loops, reciprocity 39%, 3 signals |
| Ramesh + ₹250 refunds to 30 customers | 0.0 | CLEAR | Round-1 false positive fixed |
| Ramesh + 6 retailers paying ₹10k + a buy-back from one of them (legitimate wholesale) | 45.0 | **REFER** | Only the concentration signal fires; correctly not blocked |
| Vikram with every return leg **delayed 4 days** | 71.1 | **REFER** | The reciprocity signal disappears (3-day window) |
| Delay + ₹7 jitter | 61.1 | REFER | |
| 200k txns over 20k on-us handles | — | CLEAR | **0.88 s** (was 75 s); ego-net 301 nodes, not truncated |

## Remaining issues
1. **REFER is not wired into the credit decision.** scorecard_ml.py:279/377 and main.py:196 only act on `is_fraud_flagged` (BLOCK). A REFER merchant flows on to auto-approval and 1-tap disbursal if the scorecard allows it, so "manual review" happens only on screen. In particular, a ring that simply delays repayment by 4 days drops from BLOCK to REFER and is then underwritten as normal (here Vikram's scorecard still rejects him, but a cleaner ring would not be). Fix: REFER must hold the decision (e.g. a `PENDING_REVIEW` state, no offers, an audit row, and a review-queue entry).
2. **The 3-day window is easy to dodge.** Use multi-scale windows (3, 7 and 30 days) with decaying weight, and measure net round-trip over 30 days as a separate signal.
3. **The ego-net is capped at 300 nodes by volume and there is a 0.5 s time budget.** An adversary can pad the ego-net with high-volume decoys to push a low-volume colluder out, and a busy server can truncate enumeration, so results depend on load. When `truncated` is true, the result should become REFER rather than a silently lower score. The volume cap should always keep counterparties with two-way flow.
4. **The calibration note is honest, but the weights are still expert-set.** There is no precision/recall on a labelled set and no review-outcome feedback loop. This is in the roadmap; it still prevents a 90+.
5. **On-us scope is applied only when filtering.** The merchant's own legs to off-us handles (@ybl, @okaxis) still form 2-cycles, which is correct. But "on-us" means a single `@paytm` suffix: Paytm also issues @ptyes, @ptaxis, @pthdfc and @ptsbi handles, so `on_us_suffixes` is incomplete for real data.
6. Minor: `_is_round` (line 53) is now unused because the logic is duplicated inline at line 131. `return_flow_ratio` still uses the old any-time definition (line 128). The legit-wholesale REFER fires on concentration alone, so B2B merchants will flood the review queue: consider requiring 2 signals for REFER, or scaling the threshold by segment.

## Real-life readiness
- **Data:** refunds are netted, the data is on-us scoped, loops are time-ordered, and it scales (0.9 s at 200k). Much closer to deployable. The gaps are the Paytm handle suffixes, multi-QR merchants (several handles for one merchant are not merged, so self-loops via a second QR are invisible) and the cash leg.
- **Regulation / Fair Practices Code:** reason codes support an adverse-action notice, and BLOCK needs multiple signals. But REFER without a review workflow is a compliance gap: someone flagged as suspicious is approved anyway, and there is no SLA or appeal path.
- **Operations:** the per-version cache is fine for a demo; the docstring says production uses a feature store and stream. The non-deterministic time budget must not decide outcomes.
- **Risk-head acceptance:** they would accept it as a REFER-generating rule set pending labelled validation, not as an auto-block model.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 21 | Refund, time-order, unique-loop, thinnest-leg and on-us fixes all verified. Window evasion and truncation dependence remain. |
| Problem-statement fit | 25 | 21 | Protects the book with an explainable proof, and REFER is the right concept, but it is not enforced. |
| Robustness and security | 15 | 12 | Bounded compute, salt fails closed, RBAC/consent/tokens. Incomplete on-us suffixes; padding evasion. |
| UX and demo value | 20 | 18 | Honest labels, scope banner, reason codes, governance line. Strong demo. |
| Code quality and tests | 15 | 13 | 12 targeted tests and a versioned config. Some dead code; no truncation or REFER-flow test. |
| **Total** | **100** | **85** | |

## Prioritised fix list
1. **scorecard_ml.py:279/377 and main.py:180-210** make REFER hold the decision: PENDING_REVIEW, no offers or checkout, an audit row FRAUD_REFER, and a review-queue entry. Add a test.
2. **fraud_graph.py:37,118-127** use multi-window reciprocity (3, 7 and 30 days). Add a test that a ring delayed by 4–10 days stays REFER or BLOCK with the reciprocity signal on.
3. **fraud_graph.py:152,166-170** when the work is truncated, force REFER; always keep two-way counterparties in the ego-net before the volume cap. Add a decoy-padding test.
4. **fraud_graph.py:42** on-us suffixes: add Paytm's @pt* handles, and merge all of a merchant's handles and QRs into one ego node.
5. Clean up: remove the duplicate `_is_round`, align `return_flow_ratio` with the windowed definition, and consider 2 signals for REFER, or segment-aware concentration thresholds for B2B.
