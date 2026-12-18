# F4 Fraud graph: tester score, round 3

Test setup: I ran the engine directly, and called the app in-process (TestClient on a temporary DB, deleted afterwards), with the fraud result for kirana_ramesh patched to REFER. I started no servers. pytest: **159 passed** (20 F4 tests). The 3 demo personas are unchanged (0.0 CLEAR, 0.5 CLEAR, 82.0 BLOCK), and the round-2 headless check of the Risk view showed 0 console errors. **I did not re-run the UI check this round**; the developer's run reports 0 errors.

## Probes
| Case | Score | Decision | Notes |
|---|---|---|---|
| Vikram ring, return legs delayed 4 / 10 / 20 / 35 days, + ₹7 jitter | 75 / 75 / 69 / 63 | **BLOCK** for all | The window-evasion gap is closed |
| Distributor who also buys from the merchant (₹20k out weekly, ₹8k in 3 days later) | 30.8 | CLEAR | 17% reciprocity in every window; no false positive |
| B2B: 6 retailers + a buy-back | 45.0 | CLEAR | Concentration alone no longer triggers REFER |
| Vikram + 2,000 high-volume decoy handles | 73.6 | BLOCK | Two-way counterparties are kept; not truncated (46 ms) |
| REFER flow (patched) | — | **PENDING_REVIEW** | All offers ineligible ("Under manual risk review"). KFS GET and accept return 409. One OPEN case after 2 analyze calls (idempotent). The review queue gives MERCHANT 403. |

## Remaining issues
1. **The review queue can only be read.** There is no endpoint to resolve a case (clear or decline, with reviewer, outcome and timestamp), no SLA or ageing, and no Risk UI panel for the queue. A PENDING_REVIEW merchant stays stuck for ever, and no review outcomes are captured to calibrate the expert weights. This is the main thing a risk-ops head would ask for.
2. **The merchant sees nothing specific for PENDING_REVIEW.** The Merchant tab treats it as a generic rejection; I found no copy for it in MerchantView. Under the Fair Practices Code the merchant should see "Under review, decision within N working days" and a grievance path.
3. The queue row stores `reason_codes`. In my patched run the list was empty because the patched fraud result carried the CLEAR persona's empty list. Make sure the real REFER path always stores FG codes, and add a test that asserts they are non-empty.
4. **No labelled validation yet:** the weights are still expert-set. The calibration note says so honestly. This is the remaining bar to a 90+ on real-world trust.
5. Merging all of a merchant's handles and QRs is supported in code, but no persona exercises it and it is untested end to end with a second QR loop.

## Real-life readiness
- **Data:** windowed and on-us correct (@pt* suffixes included), refunds netted, robust to delay, jitter and decoys, and fast (under 1 s at 200k txns). Remaining: cash legs, off-us loops (NPCI signals), and handle merging for multi-QR merchants in practice.
- **Compliance:** BLOCK needs several signals and REFER holds credit, which is right. But the hold has no SLA, notice or appeal, so a compliance officer would ask for a reviewer workflow and borrower communication before launch.
- **Risk-head acceptance:** acceptable for a pilot as a REFER-heavy rule set, once a case-resolution workflow exists and outcomes are logged for calibration.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 23 | All round-2 evasions closed. No false positives on the realistic legitimate patterns I tried. |
| Problem-statement fit | 25 | 22 | Protects the book while staying fair to legitimate B2B merchants. The REFER hold is real now; the merchant-side review message is missing. |
| Robustness and security | 15 | 13 | Bounded compute, truncation leads to REFER, RBAC on the queue, idempotent cases. No resolve path or SLA. |
| UX and demo value | 20 | 18 | Strong, honest risk panel. No review-queue panel, no PENDING_REVIEW copy for the merchant. |
| Code quality and tests | 15 | 13 | 20 targeted tests, versioned config. Missing tests: reason codes stored in the queue, multi-QR merging end to end. |
| **Total** | **100** | **89** | |

## Prioritised fix list
1. Add `POST /api/risk/review-queue/{id}/resolve` (RISK_OFFICER; outcome CLEAR/DECLINE, note, reviewer). On CLEAR, restore the normal decision; on DECLINE, store REJECTED_FRAUD. Write an audit row, and add SLA ageing to the queue response. Add a queue panel in RiskUnderwriterView.
2. MerchantView: a PENDING_REVIEW card ("Under review, decision within 2 working days", reason summary, grievance contact).
3. Test that a real REFER stores non-empty FG reason codes in review_queue.
4. Add a persona or test with a second merchant QR closing a loop, merged through `handles`.
5. Roadmap: log review outcomes as labels and fit or validate the weights (precision/recall), with drift monitoring on the REFER rate.
