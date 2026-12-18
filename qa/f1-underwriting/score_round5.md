# F1 Merchant cash-flow underwriting: tester score, round 5

How I tested:
- An isolated backend on :8100 (PULSE_DB_PATH=backend/test_f1r5.db, deleted afterwards) and the UI on :5180 (`--bypass-lock`). Both were stopped by PID; :8000 and :5173 were not touched.
- Probes of the scorecard, counterfactuals and integrity sweeps.
- API checks of the offers, the KFS and Flex-EDI.
- Headless Chrome over the Merchant tab for the 3 personas and the Risk tab (`scratchpad/e2e/shots/f1r5_*.png`).

Gates: pytest 44/44, smoke_test 0 failures, `npm run build` clean, 0 console errors.

HANDOVER §4 against the live API: they match.
| Persona | Live API |
|---|---|
| Ramesh | 779 (PD 0.6%) / AUTO_APPROVED / ₹60K, Flex 13% ~89 days |
| Priya | 668 (PD 4.0%) / APPROVED_FLEX_EDI / ₹65K, Flex 9% ~89 days, bounces 7 vs 0, survival +16.7% |
| Vikram | 303 (PD 96%) / REJECTED_FRAUD |

## Score

| Criterion | Pts | R4 | R5 | Notes |
|---|---|---|---|---|
| Correctness | 25 | 20 | 21 | Defence in depth works: Vikram scores 303 unflagged, a 50/30/50 ring scores 300, and both are DECLINED_SCORE. PD bands are monotone (1.0→12%). Flex interest uses the expected days, consistently across the offer, the KFS and the slider. But the "dead zone" has step cliffs, listed after the table. |
| Problem-statement fit | 25 | 22 | 23 | Tenure honesty is good ("Expected ~89 days · max 180 · interest ₹4,324"). The merchant view leads with cash-flow drivers. But the SMFG offer gives **more** credit to the more volatile merchant (see below). |
| Robustness and security | 15 | 13 | 14 | The score and the graph now agree, and the cut-off is PD-calibrated. A ring just above the dead zones (15% reciprocity, 15% round amounts, 35% top-5) still scores 680 and is approved on score alone. |
| UX and demo value | 20 | 18 | 18 | The KFS tenure note is clear, the Risk tab band table highlights the merchant's band, and there is no plan below the cut-off. The "Clean transaction pattern" row is the largest row for both approved merchants, and "Base 596" reads as below the cut-off (see below). |
| Code quality and tests | 15 | 14 | 14 | 44 meaningful tests asserting bands. There is no test on a smooth response inside the dead zone, and no test that lender offers stay within the policy share. |
| **Total** | 100 | 87 | **90** | |

Cliffs inside the "dead zone" (Correctness):
- Round amounts: 3% → 10% costs **-22 pts**, inside the claimed ≤12% dead zone.
- Reciprocity: 10% → 12% costs -22, and 15% → 20% costs **-102**.

## Round-4 items verified
1. Defence in depth: **fixed**. Ring profile 300, Vikram 303 without the flag, both declined.
2. Flex-EDI tenure honesty: **fixed**.
   - Offer: Ramesh tenure 88/89/90 days, interest priced on those days.
   - KFS: expected 88 / max 180, plus a basis note.
   - Slider: "Expected ~89 days, max 180, interest ₹4,324".
3. PD-calibrated cut-off: **fixed** (600 = 12% PD), with the band table shown in the Risk tab.
4. "Other factors" folding: implemented. No persona has rows under 3 pts, so it does not appear in the demo; it is covered by a test.
5. No combined plan below the cut-off: **fixed**. Vikram unflagged gets `[]` plus the "Re-apply after 90 days…" text.
6. HANDOVER §4: matches.

## Developer's open points
- **"No reciprocity" +57 is the largest Risk-view row.** This is a SHAP artefact: the reference population includes about 8% fraudsters, so mere absence earns big points. Acceptable in the Risk view if labelled. In the Merchant view, "Clean transaction pattern +86 / +78" is the single largest reason. That repeats the round-3 concern in merged form.
  - Better: compute SHAP against a clean-merchant background (interventional TreeSHAP with non-fraud rows), so integrity rows are ~0 for clean merchants and strongly negative for rings. Or show it as a pass check and not as points.
  - Related: the base (596) sits below the cut-off. Explain it as "average applicant incl. risky ones" or re-anchor it.
- **Volatility only +11 for Ramesh.** Acceptable: 0.18 vs 0.5 is a small difference. But the response is flat above 1.0 (1.0 and 1.5 both give 731), so a very erratic merchant is not penalised further. That weakens the Flex-EDI story slightly. Minor.
- **Vikram 303 near the floor.** Fine. PD 96%, with one -272 row. The story "both layers decline him" is coherent and better than round 4.

## Remaining fixes (prioritised)
1. **P1: the SMFG offer exceeds policy, and more so for volatile merchants.**
   - Where: `kfs_engine.py:39-41`.
   - Problem: for seasonal merchants it lowers min_score by 40 (to 580, below the PD-calibrated 600) and multiplies the limit by 1.1×1.1 = 1.21. Priya is offered ₹80K against a ₹65K policy limit (29% of GMV vs her 24% band), and Ramesh ₹65K vs ₹60K.
   - Expected: no lender offer above `limit_for`, and no lender min_score below `POLICY.cutoff`. Make seasonal tolerance mean a longer max tenure or a lower Flex %, not more principal. Add a test.
2. **P2: step cliffs inside and just after the integrity dead zones.**
   - Where: `scorecard_ml.py` `_synthetic` / XGB.
   - Problem: round amounts 3% → 10% gives -22; reciprocity 15% → 20% gives -102.
   - Expected: ≤ 3 pts change across the dead zone and a smooth ramp after it, using a monotone constraint plus more `min_child_weight`, or a parametric (logistic) term for the integrity features. Test with a sweep.
3. **P2: integrity absence is the largest merchant-facing reason.**
   - Where: "Clean transaction pattern" +86/+78, from the SHAP background in `scorecard_ml.py` `_contribs`.
   - Expected: use a clean-merchant background, or show it as a ✓ check and not as points. Also explain or re-anchor "Base 596" so that it does not sit below the cut-off.
4. **P3: Flex % defaults are high for Ramesh.**
   - Problem: 13% of daily sales (₹710/day) is more than the fixed EDI (₹704), so Flex costs more in the first 30 days (₹21.3K vs ₹20.4K).
   - Expected: the hero card should not claim it is cheaper. Consider a tenure target of ~90–100 days so Flex sits nearer 10%.
5. **P3: no volatility penalty above 1.0.** Volatility 1.0 → 1.5 gives Δ0; check the training range for this feature.
