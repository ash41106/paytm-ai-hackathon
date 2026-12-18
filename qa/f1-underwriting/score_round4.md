# F1 Merchant cash-flow underwriting: tester score, round 4

## How I tested
- Isolated backend on :8100 (PULSE_DB_PATH=backend/test_f1r4.db, deleted afterwards) and UI on :5180 (`--bypass-lock`). Both were stopped by PID; :8000 and :5173 were not touched.
- Direct probes: the scorecard, the merchant view and sensitivity sweeps of the integrity signals, GMV and Vikram without the fraud flag.
- Headless Chrome over the 3 personas (`scratchpad/e2e/shots/f1r4_*.png`).

## Gates
pytest 36/36, smoke_test 0 failures, `npm run build` clean, and 0 console errors or warnings.

## HANDOVER section 4 against the live API
| Persona | Matches | Does not match |
|---|---|---|
| Ramesh | 755 / AUTO_APPROVED / ₹60,000 | |
| Priya | 675 / APPROVED_FLEX_EDI / ₹65,000; Fixed 7 vs Flex 0 bounces | **Survival is +16.7% live, not "+20.0%"** |
| Vikram | 577 / REJECTED_FRAUD, 85/100, 36 loops | |

## Score

| Criterion | Pts | R3 | R4 | Notes |
|---|---|---|---|---|
| Correctness | 25 | 21 | 20 | The cliff is gone: 0 → 3% round amounts or reciprocity gives Δ0. The rows sum to the score in both views. But the model is now **weak on integrity**: Ramesh's profile with 50% reciprocity, 30% round amounts and 50% concentration scores **640 and would be approved** if the graph missed it. The 600 cut-off sits near PD ≈ 63% (Vikram 577 = PD 0.78, Priya 675 = 0.15). The HANDOVER survival figure is stale. |
| Problem-statement fit | 25 | 22 | 22 | The merchant explanation now leads with cash-flow drivers. Flex-EDI on Priya's ₹65K takes **206 days vs a 90-day tenure** (Ramesh: 145 vs 91). This is not disclosed as a longer term or as extra interest cost on the offer. |
| Robustness and security | 15 | 13 | 13 | The daily dedupe works: 2 refreshes give 1 row and the chain is valid. Neutral labels are shown in the UI. Fraud defence now depends almost entirely on the graph detector, with no score backstop. |
| UX and demo value | 20 | 18 | 18 | The merged "Clean transaction pattern" row works (+23 Ramesh, +20 Priya, and the totals reconcile). Ramesh's "₹1.66L Monthly UPI GMV −1" row is confusing to show a merchant. |
| Code quality and tests | 15 | 13 | 14 | The tests are good and deterministic. There is no test that a high-integrity-risk profile stays below the cut-off without the flag. The tests pin exact scores 5 pts from band edges, so they are fragile. |
| **Total** | 100 | 87 | **87** | |

## Round-3 items verified
1. Integrity cliff: **fixed**. Round amounts 0/3/10/20% give 755/755/750/745, and reciprocity 0/3/10% gives 755/755/754.
2. Merged merchant row: **fixed**. Base 675 + merchant rows = 755/675/577. Vikram keeps his negative integrity rows separate.
3. Neutral persona labels: **fixed** ("Vikram · VM Traders · Noida", "General trading merchant").
4. Daily audit dedupe: **fixed**. It is verified in the chain.

## Developer's questions
- **Ramesh 5 pts above the 750 band edge.** Acceptable for a demo, since the band is policy and not noise. But the pinned test and HANDOVER will break on any retrain. Assert the band (≥ 750), not 755. The one tip shown (+17 pts) does give him a safety margin.
- **Vikram 577: "the score alone nearly passes him, the graph catches him".** Coherent as a defence-in-depth story, but it exposes a real gap.
  - 58% circular volume costs only -83 pts, and a milder ring passes the score (640, probe above).
  - Unflagged, Vikram would also be offered a "combined plan" ending at 599, which does not reach 600 (a "path" that does not lead to eligibility).
  - Fix: restore a strong monotone penalty above ~10% reciprocity (keep the dead zone below it), so the score and the graph agree. Or, if the story is kept, say it explicitly in the Risk tab ("score-only would decline at 577; graph is the hard stop").
- **Priya's survival at ₹65K.** Re-checked: it is now **+16.7%** (fixed stress days 10 vs 5). Update HANDOVER §4 and any pitch copy that says 20%.
- **Ramesh's GMV row −1.** It is technically right (₹1.66L is slightly below the training mean of about ₹1.9L), but it reads as a penalty for good sales. In the merchant view, fold rows with |pts| ≤ 2 into "Other factors" so the visible rows still sum.

## Remaining fixes (prioritised)
1. **P1: integrity signals are too weak in the score.**
   - Where: `scorecard_ml.py` `_synthetic`, the logit terms for reciprocity and round amounts above the dead zone.
   - Expected: reciprocity ≥ 30% or round amounts ≥ 30% pushes a clean-cash-flow profile below 600. Add a test on that profile with `is_fraud_flagged=False`.
2. **P1: Flex-EDI term overrun is undisclosed.**
   - Where: `flex_edi_engine.py` summary, the offer and KFS copy.
   - Problem: 206 vs 90 days for Priya.
   - Expected: show "expected repayment ~206 days, extra interest ₹X" on the offer and KFS, or cap the tenure. An RBI KFS needs the true expected tenor and cost.
3. **P2: the 600 cut-off is at PD ≈ 63%.**
   - Where: `scorecard_ml.py` `CreditPolicy.cutoff`.
   - Expected: calibrate the cut-off to a target PD (e.g. ≤ 20%, about score 665), or show the PD per band in the Risk tab, so that the judge question "you approve at 60% PD?" has an answer.
4. **P2: HANDOVER §4 survival is stale.** It says +20.0%; the live value is +16.7%. Fix the README too if it is quoted there.
5. **P2: the merchant view shows tiny confusing rows** (GMV −1). Fold |pts| ≤ 2 into "Other factors" and keep the sum exact.
6. **P3: tests pin exact scores at band edges** (755, 675). Assert the band and decision instead. Also: an unflagged DECLINED_SCORE combined plan should not be shown when `reaches_cutoff` is false, or it should be labelled "progress, not yet eligible".
