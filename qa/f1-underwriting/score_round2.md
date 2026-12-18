# F1 Merchant cash-flow underwriting: tester score, round 2

How I tested: an isolated backend on :8100 (PULSE_DB_PATH=backend/test_f1r2.db, deleted afterwards) and the UI on :5180 (`vite --bypass-lock`). Both were stopped by PID; :8000 and :5173 were not touched. I ran direct Python probes of `underwrite_profile`, `Scorecard.evaluate` and `counterfactuals` on the 3 personas plus synthetic declined and low-GMV profiles. I also swept `trading_hours_consistency` and ran headless Chrome over the 3 personas (screenshots `scratchpad/e2e/shots/f1r2_*.png`).
Gates: pytest 25/25 pass with no skips, smoke_test 0 failures, `npm run build` is clean, and the browser console shows 0 errors or warnings.
Demo numbers: Ramesh 784 / ₹60K AUTO_APPROVED, Priya 697 / ₹75K APPROVED_FLEX_EDI, Vikram 495 REJECTED_FRAUD. These match the updated HANDOVER.

## Score

| Criterion | Pts | R1 | R2 | Notes |
|---|---|---|---|---|
| Correctness | 25 | 15 | 20 | The points reconcile exactly. NaN/inf, zero and one-transaction inputs are guarded, and the thin-file and low-GMV declines are honest. The limit rounds down and is monotonic. The new feature is out of distribution for the model, and APR tips appear for merchants who are not approved (see below). |
| Problem-statement fit | 25 | 18 | 21 | The fraud path no longer gives evasion tips, the time frames are realistic, and the peak-hours advice is gone. The hero merchant's #1 driver is still "trading hours" (+35), and on the low-GMV path the tips do not address the actual blocker. |
| Robustness and security | 15 | 10 | 12 | Consent 403, 422 on unknown ids, audit dedupe within 60 s, and no detector internals leak on the fraud path. A GET still writes audit rows, the dedupe is time-based only, and the fraud summary overstates the evidence. |
| UX and demo value | 20 | 15 | 17 | All rows are visible, with "Base 660 + factors = score". The KPI is relabelled correctly ("73%, 20% of 714 payers came back"). The fraud page repeats the appeal text twice. A merchant-facing "-9 pts: Model calibration offset" row raises questions. The "98% → 99%" tip is trivial. |
| Code quality and tests | 15 | 5 | 11 | The `CreditPolicy` dataclass and 25 meaningful tests (demo numbers, reconciliation, limit invariants over a grid, NaN, consent, dedupe) are good. But 2 tests are conditional: they can pass without asserting anything. There is no test for the trading-hours weighting, for the low-GMV tips or for the UI. |
| **Total** | 100 | 63 | **81** | |

## Round-1 fixes verified (independently)
- Tests exist and pass (fix 1). Verified.
- Repeat metric is split: `repeat_sales_share` 0.732 vs `repeat_customer_share` 0.196. The reason row, the KPI and the API agree (fix 2). Verified.
- NaN/inf/zero/one-transaction inputs give finite features and DECLINED_THIN_FILE (fix 3). Verified.
- DECLINED_LOW_GMV has an honest message. Probe: score 639 at ₹40k gives "clears the 600 cut-off … reaches about ₹50,000". `floor` rounding is used. `limit_for(800, 10000) == 0` (fix 4). Verified.
- Fraud gets no numeric tips and the appeal has no ₹ amount (fix 5). Verified.
- Time frames are 30/90 days with a rolling window, no peak-hours tip, the minimum is +5 pts, and a declined merchant gets only tips that reach the cut-off or a combined plan (fix 6). Verified. The probe at score 561 gives one combined plan reaching 620.
- Residual is relabelled and the clip row is separate (fix 7). Partly done: the label changed, but the root cause (BASE_SCORE pinned to the mean margin, not the SHAP bias) was not fixed. The -9/-10/-11 constant remains.
- UI shows all rows plus a total line (fix 8). Verified in the screenshots.
- Feature redefined (fix 9). Done, but see P0 below.
- `base_apr_pct` is null unless approved (fix 11). Verified.

## Prioritised remaining fixes

1. **P0: the trading_hours_consistency weight is not justified and the feature is out of distribution.**
   - Where: `scorecard_ml.py:68` (training draw `rng.beta(6,4)`) and `:73` (logit `-1.2*(pk-0.6)`).
   - Problem: the model was trained on a generic Beta(6,4) column (p5–p95 = 0.34–0.83), but the new histogram-intersection metric gives kirana 0.898, above the training p95. The model therefore extrapolates on its steepest region. Sweep for Ramesh: 0.8 → 756, 0.9 → 784, 1.0 → 816. A 10 pp change is worth 28–32 pts, more than repeat sales over its whole 0.3 → 0.9 range (+37) and the single largest driver (+35) for the hero merchant. "Opening hours that overlap week to week" is not a recognised repayment driver that justifies this.
   - Expected: generate the training column from the same metric's realistic range (e.g. Beta fit to 0.6–0.95), cut its logit weight (≤ 0.4), and add a test that this feature is not the top driver for a merchant with typical values.
2. **P1: tips on the low-GMV path do not address the blocker, and APR deltas are shown to non-approved merchants.**
   - Where: `scorecard_ml.py:327` (`declined = score < CUTOFF`) and `:342`.
   - Problem: for DECLINED_LOW_GMV (score ≥ 600) the advisor shows "Collect every day … +21 pts and -0.8% APR", but no tip unlocks a loan. The `-x% APR` badge implies a rate the merchant does not have.
   - Expected: treat any non-approved decision as declined. For DECLINED_LOW_GMV, keep only tips that make `limit_for > 0` (GMV growth) and drop the APR deltas. Add a test.
3. **P1: the calibration offset is still a constant -9 to -11 pts on every merchant's "Why this score".**
   - Where: `scorecard_ml.py:108` (`expected_margin` = mean margin) and `:120`.
   - Expected: anchor BASE_SCORE to the TreeSHAP bias (`c[-1]`) so the remainder is rounding only (|offset| ≤ 2). Otherwise hide the row from the merchant view and keep it in the Risk tab. A merchant seeing "-9 pts: Model calibration offset" will ask why.
4. **P2: the fraud summary overstates the evidence.**
   - Where: `scorecard_ml.py:208-209`.
   - Problem: it says the 58% comes from accounts "you pay back within 24 hours, in round amounts", but only 16% of collections are round amounts.
   - Expected: drop "in round amounts" or quote the round share separately. A fraud accusation must be exactly evidenced.
5. **P2: the appeal text is duplicated on the fraud page.**
   - Where: `MerchantView.tsx:111` and `:222`.
   - Problem: the "Path to a fresh review" card and the footer of the rejection card show the same sentence.
   - Expected: show it once. The demo grievance address `lending.gro@paytm.example` should look like a real GRO contact or be labelled as a placeholder.
6. **P2: trivial tip.**
   - Where: `scorecard_ml.py:282` (active-days tip).
   - Problem: Ramesh is told to "Collect on your Soundbox every day for the next 30 days (98% → 99%)" for +5 pts. It passes `MIN_TIP_POINTS` exactly.
   - Expected: skip it when the active share is already ≥ 95%, or raise the threshold for tips that do not change the limit to ~8 pts.
7. **P2: conditional tests can pass vacuously.**
   - Where: `tests/test_underwriting.py:47` (`if sr["score"] == 300`) and `:152` (`pytest.skip` if the profile is not declined).
   - Expected: build profiles that deterministically hit those branches and assert unconditionally. Also add tests for item 1 (driver ranking), item 2 (low-GMV tips) and the fraud summary wording.
8. **P3: a GET still has side effects.**
   - Where: `main.py:140-150`.
   - Problem: the dedupe is time-based (60 s) and keyed on (subject, score, decision), so a refresh after 61 s writes a new chained row.
   - Expected: POST /decision or dedupe per consent hash per day.
9. **P3: `weekend_vs_weekday_ratio` is still computed and returned but unused** (`feature_engine.py:63-66`). Use it or drop it.
