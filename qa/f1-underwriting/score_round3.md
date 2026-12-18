# F1 Merchant cash-flow underwriting: tester score, round 3

How I tested: an isolated backend on :8100 (PULSE_DB_PATH=backend/test_f1r3.db, deleted afterwards) and the UI on :5180 with `--bypass-lock`. Both were stopped by PID; :8000 and :5173 were not touched. I ran direct probes of the scorecard, the counterfactuals and sensitivity sweeps, then a headless Chrome pass over the 3 personas (`scratchpad/e2e/shots/f1r3_*.png`).
Gates: pytest 30/30 pass with no skips, smoke_test 0 failures, `npm run build` is clean, and the browser console shows 0 errors or warnings.

HANDOVER §4 against the live API: they match.
- Ramesh: 794 / AUTO_APPROVED / ₹60,000, crunch ₹6,800.
- Priya: 685 / APPROVED_FLEX_EDI / ₹75,000.
- Vikram: 499 / REJECTED_FRAUD, fraud score 85, 36 loops, -105 pts.

## Score

| Criterion | Pts | R2 | R3 | Notes |
|---|---|---|---|---|
| Correctness | 25 | 20 | 21 | Trading hours is now in distribution (0.9 → 1.0 = 0 pts, 0.6 → 0.9 = +16). The base is anchored to the SHAP bias, so there is no constant offset row. A new cliff appeared: round-amount share 0 → 2% costs Ramesh **-36 pts** (794 → 758), and reciprocity 0 → 2% costs -15. A normal kirana with a few ₹1,000 payments would drop sharply. |
| Problem-statement fit | 25 | 21 | 22 | Low-GMV tips now unlock a limit, trivial tips are gone, and the fraud wording is exact. But the hero merchant's explanation now leads with "not a fraudster" signals (see below). |
| Robustness and security | 15 | 12 | 13 | The grievance address is labelled a placeholder, the fraud summary is evidence-exact, and audit-on-GET is documented with the 60 s dedupe. A GET still writes audit rows. |
| UX and demo value | 20 | 17 | 18 | The appeal is shown once, there is no calibration row, and the totals reconcile. The persona dropdown still says "Circular-Trade Fraudster" next to a merchant-facing view (demo-only, minor). |
| Code quality and tests | 15 | 11 | 13 | The tests are deterministic and cover driver ranking, training range, low-GMV tips, trivial tips and fraud wording. There is no test guarding against cliffs in the fraud-signal features. |
| **Total** | 100 | 81 | **87** | |

## Round-2 items verified
1. Trading-hours OOD and weight: fixed. The feature is +3 pts for Ramesh and flat above 0.9.
2. Low-GMV and non-approved APR deltas: fixed. The DECLINED_SCORE probe shows no APR, and every tip unlocks ₹10K.
3. Calibration offset: fixed. There is no offset row, and base + rows = score.
4. Fraud summary overclaim: fixed ("…and 16% of collections are round-figure amounts").
5. Duplicate appeal: fixed. The grievance address is labelled as a demo placeholder.
6. Trivial active-days tip: fixed. Ramesh gets 1 tip (GMV, +₹10K).
7. Vacuous tests: fixed (30 tests, no skip).
8. GET side effect: documented as deliberate, not changed. Acceptable for the demo.
9. `weekend_vs_weekday_ratio`: removed.

## Open question: fraud-absence signals as Ramesh's #1 and #2 reasons
**Not acceptable as is.** "+34 Organic (non-round) ticket amounts" and "+32 No circular-trade reciprocity" together give 66 of his +134 points. For a merchant this reads as "your best quality is that you are not a fraudster". It does not tell him what to keep doing. It also reveals that the model rewards *exactly zero* round amounts, which is the same cliff noted above.

The two signals are legitimate hygiene checks, not creditworthiness drivers. Expected:
- In the merchant view, merge them into one row, "Clean transaction pattern (no circular or round-figure trading) +66", placed after the cash-flow drivers, or show them as a pass/fail check.
- Keep the split rows in the Risk Officer view.
- Fix the cliff (below) so the points are smaller and smooth.

## Remaining fixes (prioritised)
1. **P1: fraud-signal cliff.**
   - Where: `scorecard_ml.py` `_synthetic`, the non-fraud draws for round_amount and reciprocity (`beta(1,30)` / `beta(1,40)`) and their logit weights.
   - Problem: the tree splits near 0, so 0% → 2% round amounts costs 36 pts.
   - Expected: give genuine merchants a realistic organic round-amount share (≈ 2–8%) in training, or floor the feature (e.g. `max(0, v - 0.05)`) so small organic shares score neutral.
   - Test: Ramesh at round share 0.03 stays within 10 pts of his baseline.
2. **P1: merchant-facing reason ordering.**
   - Where: `scorecard_ml.py` `evaluate` and `MerchantView.tsx` (the "Why this score" list).
   - Expected: group reciprocity and round-amount as one "Clean transaction pattern" row, after the cash-flow drivers, in the Merchant view. Keep the detail in the Risk view, and keep base + rows = score.
3. **P3: persona labels.** The demo dropdown reads "Vikram: Circular-Trade Fraudster" (persona name, `data_generator.py`). Use a neutral label such as "Vikram: Trader, Noida (risk case)" so the merchant-facing story does not pre-judge.
4. **P3: audit on GET** (`main.py` analyze). This is deliberate. Consider a consent-hash-per-day dedupe for production.
