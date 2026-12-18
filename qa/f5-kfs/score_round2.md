# F5 KFS and multi-lender marketplace: tester score, round 2

Test setup: TestClient on a temporary DB, plus backend :8100 and UI :5180 in headless Chrome. Test DBs were deleted and only my own PIDs were stopped. pytest: **173 passed** (13 in test_kfs.py). In the UI, the KFS opened for Ramesh and Priya; the Hindi toggle renders Devanagari, Accept is disabled until the box is ticked, and the hash-bound accept succeeds with a "Sanctioned (simulated)" message. **0 console errors.**

## Round-1 items, re-verified
| # | Item | Status |
|---|---|---|
| 1 | Limit cap and 600 floor (carry-over) | **Closed.** Every lender offers ≤ the policy limit (Ramesh 60k ×3, Priya 65k ×2). SMFG's cut-off is 600. The 1.1× amount appears only as a `counter_offer` needing the lender's approval. |
| 2 | Cooling-off dates | **Closed.** Ends 2026-12-21, first deduction 2026-12-22, nothing deducted during cooling-off, the fee is refunded on exit. The accept response agrees. |
| 3 | Idempotent accept | **Closed.** A retry, or a different lender, returns the existing sanction with `idempotent_replay: true` and the message "no second loan was created". Reset by MERCHANT returns 403. |
| 4 | Binding KFS | **Closed.** `kfs_sha256` is required. A wrong hash returns 409, and so does the hash of a KFS built for a different Flex %. The hash is stored in the audit row and the sanction letter. |
| 5 | APR cap and neutral sort/badges | **Closed.** All-in APR ≤ 36% (Priya: both offers at 36.0% after the fee is reduced). Sorted by all-in APR, and the badges are computed over eligible offers only. |
| 6 | Disclosures | Mostly closed: EN/हिं toggle, recovery-agent and privacy fields, sanction letter stub. |
| 7 | test_kfs.py | Closed (13 tests). |

## Remaining issues
1. **The LSP sets the lender's processing fee.** To meet the 36% all-in cap, the engine cuts SMFG's fee from 2.25% (₹1,726) to ₹1,234, and to ₹733 at a 12% Flex. So the fee depends on the merchant's Flex % choice. In reality the fee is the lender's term and should be fixed; the cap should be met by the lender's pricing, or the offer should be shown as ineligible. As it stands, the KFS fee of a regulated entity changes because of an LSP-side slider, which a compliance officer would question.
2. **After a sanction, the analyze response and the Merchant tab do not show the active loan.** Offers still appear eligible with "View KFS & Accept". Accept safely replays, but the UI should show "Active sanction SAN-… with SMFG" and hide the new offers.
3. **Carry-over: the worst-case APR is still lower than the expected one** (Priya scenarios 34.51 / 36.0 / 32.66) with no explanation in the KFS. Lead with the total payable and add a one-line reason.
4. **Carry-over: the headline card and slider price different lenders.** Still open.
5. The hash covers the dates, so a preview opened before midnight and accepted after it returns 409 `KFS_CHANGED`. That is correct behaviour, but the UI should re-fetch and show "Terms updated, please review" rather than a bare error (not verified in the UI).
6. Real-life gaps that are documented, not coded: there is no lender API handshake (e-sign, mandate, disbursal webhook), and the sanction lifecycle has no DISBURSED or CLOSED states.

## Real-life readiness
- **DLD 2025:**
  - The LSP role, direct disbursal, no pool account, all lenders listed with reasons, neutral ordering, the KFS with an all-in APR and scenarios, a binding acknowledgement, a 3-day cooling-off, the GRO and the Ombudsman, and a vernacular toggle are all present.
  - Blocking: none.
  - A compliance officer would still raise the LSP-adjusted fee (issue 1).
- **Operations:** the idempotency and hash binding are production patterns. The lender integration is simulated and labelled as such.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 22 | All round-1 defects fixed. The fee depends on the Flex %, and the worst-case APR is unexplained. |
| Problem-statement fit | 25 | 22 | A transparent, neutral, binding KFS is exactly the "trust" story. |
| Robustness and security | 15 | 13 | Idempotency, hash binding, RBAC on reset, consent. |
| UX and demo value | 20 | 17 | Hindi toggle, dated cooling-off, sanction letter. The active sanction is not reflected, and the lender mismatch between card and slider remains. |
| Code quality and tests | 15 | 14 | 13 focused tests, clean single source of truth. |
| **Total** | **100** | **88** | |

## Prioritised fix list
1. **kfs_engine offer_menu / build_kfs:** keep the lender's fee fixed. If the all-in APR would exceed 36%, cap through the lender's APR adjustment (stated as the lender's pricing), or mark the offer ineligible with a reason. The fee must not vary with the Flex %.
2. **main.py analyze plus MerchantView:** return `active_sanction` and render an "Active loan" card in place of the offers.
3. **KFS scenarios:** show the total payable first, plus a note: "a longer tenure spreads the fixed fee over more days, so the annualised APR is lower even though you pay more in total".
4. Let the slider select the lender, so the card, the slider and the KFS show one lender.
5. **KfsModal:** on a 409 `KFS_CHANGED`, re-fetch automatically and highlight what changed.
