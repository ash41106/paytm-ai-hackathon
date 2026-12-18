# F5 KFS and multi-lender marketplace: tester score, round 1

Scope: backend/kfs_engine.py (offer_menu, build_kfs), `GET /api/kfs/{m}/{lender}`, `POST /api/kfs/accept`, the offer cards in MerchantView and KfsModal.tsx.

Test setup: TestClient on a temporary DB, plus backend :8100 and UI :5180 in headless Chrome. I opened the KFS and accepted it for every eligible persona. Test DBs were deleted and only my own PIDs were stopped. **0 console errors.** In the UI the Accept button stays disabled until the box is ticked; the KFS shows APR, cooling-off, the GRO/nodal officers and the LSP role.

## API results
| Check | Result |
|---|---|
| Offer menu (Ramesh 779 / limit ₹60k) | Hero 60k at 20.84%, Aditya Birla 60k at 22.84%, **SMFG 65k at 24.34% (above the policy limit; the 1.1× factor applies even when not seasonal)** |
| Offer menu (Priya 668 / limit ₹65k) | Aditya Birla 65k, **SMFG 80k (1.21× the policy limit)**, lender cut-off shown as **580** (below the 600 policy cut-off) |
| Vikram (fraud) | All ineligible with a reason; accept returns 409 |
| Accept without the cooling-off acknowledgement / ineligible lender / flex_pct 30 / revoked consent | 422 / 409 / 422 / 403 |
| Accept twice | **200 and 200: two sanctions, two decision ids** (not idempotent) |
| KFS SMFG for Priya | All-in APR **39.43%**, fee ₹2,124, net ₹77,876, `first_due_date` = tomorrow |
| Accept response | `cooling_off_ends` = **2026-12-19 (tomorrow)**, but the KFS says the cooling-off is 3 days |

## Issues
1. **Carry-over is still open (kfs_engine.py:41-44).** The seasonal lender lowers its cut-off by 40 (to 580, below the 600 policy cut-off) and multiplies the limit by 1.1 × 1.1. The 1.1× `limit_factor` alone also pushes Ramesh to ₹65k against a ₹60k limit. The UI actually sanctioned ₹65,000 for Ramesh and ₹80,000 for Priya. The marketplace overrides the risk policy that the scorecard and HANDOVER claim ("38% of GMV, rounded down"). Fix: `principal = min(limit, …)` and `min_score = max(600, …)`. If a lender's appetite is genuinely higher, that has to come from the lender's own BRE and be disclosed, not be silently multiplied by the LSP.
2. **The cooling-off date is wrong, and deductions start inside the cooling-off period.** main.py:320 returns `cooling_off_ends = first_due_date` (today + 1), while kfs_engine sets `first_due_date = today + 1` and the period is 3 days. Expected: `cooling_off_ends = disbursal + 3 days`, and the first Flex deduction on or after that date (or a statement that deductions during cooling-off are refunded on exit).
3. **Accept is not idempotent (main.py:305-321).** Double-tapping, or a network retry, sanctions twice. Use an idempotency key, or one ACTIVE sanction per merchant per lender, returning the existing decision.
4. **There is no binding KFS artefact.** The accept call rebuilds the KFS (with a new "ACCEPT-" id and the current time) rather than accepting the exact document the borrower saw; nothing stores a KFS hash or version. RBI requires the KFS to be provided before execution and acknowledged. The preview's `kfs_id` and a content hash should be sent with accept, rejected if the terms changed (409), and stored in the audit row.
5. **The APR shown exceeds the product's own 36% cap.** SMFG for Priya has an all-in APR of 39.43% (fee annualised over 91 days), while the Flex engine clamps the illustrative APR to 36%. Either the cap is on the nominal rate (say so in the KFS) or the offer must be priced inside it.
6. **Neutrality wording:** `highlight` badges are static. Hero is labelled "Lowest APR" even when it is ineligible (Priya, Vikram), and "Lowest APR" ignores the processing fee: by all-in APR, Hero is not necessarily cheapest. Compute the badges from the eligible offers using all-in APR, and sort by all-in APR or total cost, not by the nominal rate.
7. **Cooling-off wording** ("no processing-fee retention beyond the actual cost") is ambiguous. DLD 2025 allows a reasonable, disclosed one-time cost to be retained. State the exact ₹ amount retained on exit.
8. **Missing for DLD 2025:**
   - a vernacular/local-language KFS option;
   - a digitally signed or e-stamped sanction letter;
   - the lender's privacy policy link and the recovery-agent disclosure;
   - the DLA/LSP list link.
   The fields are mostly present, but these are the items a compliance officer checks.
9. Carry-over item 16 (the headline card and the slider price different lenders) is still open, so the APR on the card differs from the KFS the merchant opens from the slider context.

## Real-life readiness
- **Regulation:**
  - Good: the LSP role is disclosed, disbursal goes directly bank to bank, there is no pool account, GROs and the Ombudsman are listed, there is a 3-day cooling-off period, all lenders are shown with ineligibility reasons, and no paid ranking exists.
  - Blocking for compliance: (1) the LSP inflates limits above the policy cap, (2) the cooling-off end date is wrong, (4) there is no binding KFS version on acceptance, and (3) duplicate sanctions are possible.
- **Operations:** the accept flow writes only an audit row. There is no lender API handshake (sanction → e-sign → mandate → disbursal), no status machine (SANCTIONED → DISBURSED → ACTIVE), and no reconciliation. That is acceptable for a demo only if it is labelled as simulated, which it is in the module docstring but not in the UI success message.
- **Risk:** lender cut-offs and APR adjustments are hard-coded by the LSP. In reality each NBFC's BRE decides and the LSP only routes, so the marketplace should consume lender decisions rather than imply them.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 16 | Limits above policy, wrong cooling-off date, APR above the cap. |
| Problem-statement fit | 25 | 20 | A neutral multi-lender choice with full disclosure is a strong trust feature. |
| Robustness and security | 15 | 9 | Non-idempotent accept, no binding KFS, but consent/422/409 are correct. |
| UX and demo value | 20 | 17 | A clear, printable KFS with the acknowledgement gate; 0 console errors. Static badges mislead. |
| Code quality and tests | 15 | 10 | One source of truth with the Flex sim. No dedicated test_kfs.py for limit caps, idempotency, cooling-off dates or neutrality sorting. |
| **Total** | **100** | **72** | |

## Prioritised fix list
1. **kfs_engine.py:41-44** cap `principal` at the policy `limit` and `min_score` at ≥ 600. Remove `limit_factor` > 1, or present it as the lender's own counter-offer with a separate approval.
2. **main.py:320 and the kfs_engine `first_due_date`** set `cooling_off_ends = today + 3`. Start the first deduction after cooling-off, or disclose the refund on exit. Fix the UI copy.
3. **main.py:305-321** add an idempotency key, or one active sanction per merchant, and return the existing decision on retry.
4. Preview → accept binding: include `kfs_id` and a `kfs_sha256` from the preview; on accept, recompute, return 409 on mismatch, and store the hash in the audit details.
5. Enforce the 36% cap on the all-in APR, or document clearly that the cap applies to the nominal rate. Sort and badge the offers by all-in APR or total cost, computed only over eligible offers.
6. Add a KFS language toggle (Hindi at minimum), the recovery-agent and privacy-policy fields, and a sanction-letter stub.
7. Add `backend/tests/test_kfs.py` covering the limit cap, the 600 floor, idempotent accept, cooling-off date maths, neutral sort/badges, the APR cap and KFS hash binding.
