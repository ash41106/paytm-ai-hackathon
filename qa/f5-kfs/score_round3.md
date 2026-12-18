# F5 KFS and multi-lender marketplace: tester score, round 3

Test setup: TestClient on a temporary DB, plus backend :8100 and UI :5180 in headless Chrome. Test DBs were deleted and only my own PIDs were stopped. pytest: **175 passed**. The KFS opens and is accepted for Ramesh and Priya, and the Hindi toggle works. **0 console errors.**

## Round-2 items, re-verified
| # | Item | Status |
|---|---|---|
| 1 | Fixed lender fee | **Closed.** SMFG's fee is ₹1,725.75 at both 8.5% and 6% Flex. The lender rate is lowered to 25.78% (disclosed) so the all-in APR is 35.98%. `max_flex_pct` 8.5 is enforced: Flex 12% returns 409 and 8.5% returns 200. |
| 2 | Active loan | **API closed, UI partly.** `analyze.active_sanction` is returned after accept. But in the UI, **the offers stay on screen after Accept and Close**: `onAccepted` (App.tsx:167) only bumps the audit tick and does not reload the analysis, so the "Active loan" card (MerchantView.tsx:136) appears only after a persona switch or a reload. My headless run saw 0 Active-loan cards and 3 / 2 "View KFS" buttons right after accepting. |
| 3 | Scenario note | **Closed.** Total payable comes first (70,463 / 69,361 / 74,816), with the fee-spreading explanation. |
| 4 | One lender everywhere | **Closed.** `priced_lender_id` (Ramesh → Hero 20.84%, Priya → SMFG 25.78%), a lender picker on the slider, and the KFS clamped to that lender's max Flex %. |

## HANDOVER section 4: F3 numbers that no longer match (analyze now prices the cheapest lender)
| Persona | Field | HANDOVER | Now | Status |
|---|---|---|---|---|
| Ramesh (Hero 20.84%) | avg/day ≤ EDI | ₹689.72 ≤ ₹704.21 | **₹686.43 ≤ ₹700.92** | changed |
| | Flex vs Fixed total | ₹63,454.16 vs ₹63,926.16 | **₹63,151.69 vs ₹63,623.69** | changed (the ₹472 difference is unchanged) |
| | 12.5%, 92 days, 2 expected bounces, stress 9 vs 8, 5% → 180-day max | same | same | OK |
| Priya (SMFG 25.78%) | expected days | 96 | **95** | changed |
| | avg/day ≤ EDI | ₹725.66 ≤ ₹770.80 | **₹730.12 ≤ ₹768.13** | changed |
| | Flex vs Fixed total | ₹69,663.76 vs ₹72,502.66 | **₹69,361.41 vs ₹72,232.87** | changed |
| | Flex interest less | ₹242.90 | **₹275.46** | changed |
| | With a 1-EDI bank buffer, Flex costs more by | ₹291 | **₹229.55** | changed |
| | 8.5%, 7 vs 0 bounces (30 days), stress 3 vs 0, out-of-sample 7.5% fails (210 days) | same | same | OK |

The HANDOVER row should also name the priced lender and rate (Hero 20.84% / SMFG 25.78% list 28.78%).

## Remaining issues
1. **The UI does not refresh after Accept** (App.tsx:167 / MerchantView.tsx:209). `onAccepted` should also reload `analysis`, so the Active-loan card replaces the offers at once. Otherwise a judge clicking Accept sees the same offers again.
2. **The LSP decides the lender's rate cut.** "The lender lowers its own rate" to meet the cap is still computed in Paytm's code. It is disclosed now, but in production the cut must come from the lender's own pricing response (a lender API) rather than the LSP's code. It also makes the "seasonal-risk" lender the *cheapest* for Priya (25.78% vs 27.01%), which a risk head would query.
3. **F3 carry-over:** Priya's out-of-sample test still fails (210 days), yet the expected loss stays ₹0 even with the 50%-sales slow-period paths. Show the out-of-sample failure as the headline risk, or floor the expected loss with it.
4. **The HANDOVER section 4 numbers are stale** (table above).

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 23 | Fixed fee, cap, max Flex and one priced lender verified. HANDOVER drift. |
| Problem-statement fit | 25 | 23 | Transparent, neutral and binding: a strong trust story. |
| Robustness and security | 15 | 13 | Idempotent, hash-bound, Flex range enforced per lender. |
| UX and demo value | 20 | 17 | Lender picker and scenario note are good. The stale offers after Accept hurt the live demo. |
| Code quality and tests | 15 | 14 | 16 KFS tests. |
| **Total** | **100** | **90** | |

## Fix list
1. App.tsx:167: `onAccepted={() => { setAuditTick(t => t + 1); void load(merchant) }}`. Add a headless assertion that the Active-loan card appears and the KFS buttons disappear.
2. Update the HANDOVER section 4 F3 numbers for Ramesh and Priya (above), and name the priced lender.
3. Label the rate reduction as "indicative; final rate from the lender's pricing API". Route it through a lender-response stub so the LSP never sets the lender's price.
4. F3: reconcile Priya's out-of-sample failure with EL = 0 in the Risk view.
