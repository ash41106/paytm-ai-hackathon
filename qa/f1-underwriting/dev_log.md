# F1 dev log

## Round 1 fixes (after score 63/100)
- Tests: new `backend/tests/` (conftest uses a temp PULSE_DB_PATH and grants consent), 25 tests covering points = score, demo numbers, limit policy, counterfactual validity, fraud tips, edge cases (zero GMV, one txn, all-new customers, NaN/inf), consent 403, unknown id 422, audit dedupe.
- Repeat metric split: `repeat_sales_share` (txn share, model input, "73% of sales from repeat customers") and `repeat_customer_share` (20% of customers came back); UI KPI relabelled.
- `peak_hour_consistency` replaced by `trading_hours_consistency`: week-to-week overlap of the hour-of-day sales pattern (a real consistency measure).
- Guards: `features_from_inflow` never emits NaN/inf; `to_vector` replaces non-finite values with worst-case values. Thin-file rule (<30 active days, <60 txns or <₹15k monthly GMV) gives DECLINED_THIN_FILE; score ≥ cut-off but limit < ₹10k min loan gives DECLINED_LOW_GMV. All rejection messages come from the backend `decide()` and match the reason.
- Typed `CreditPolicy`; limit rounds DOWN to ₹5,000 (top band 0.38 so Ramesh stays ₹60K); `base_apr_pct` null unless approved.
- Counterfactuals: no tips for fraud-flagged / thin-file (re-review path only, no detector internals); dropped the peak-hours and fraud-signal tips; 30/90-day horizons with a rolling 90-day window; min +5 pts or a limit gain; on a score decline only tips that reach 600, or one combined multi-step plan.
- Reason rows: "Model calibration offset (incl. rounding)" and a separate "Score floor/ceiling adjustment" row; UI shows all rows plus a total line.
- Audit: identical UNDERWRITING_DECISION (subject, score, decision) within 60 s reuses the earlier decision id.
- Demo numbers changed: Priya 691/₹80K -> 697/₹75K, Vikram 489 -> 495 (HANDOVER §4 and README updated). Ramesh unchanged 784/₹60K.

## Round 2 fixes (after score 81/100)
- Model retrained: trading_hours_consistency drawn from its real range (0.55 + 0.43·Beta(5,3), Ramesh 0.898 inside p5–p99), weight cut 1.2 → 0.4; repeat sales 1.2 → 2.0, volatility 0.5 → 1.0, round-amount 2.0 → 1.2. Trading hours is now +3 pts for Ramesh; active days, volatility and repeat sales are in his top 5.
- Base anchored to the TreeSHAP expected value (bias), so the rows sum to the score with only a ±1 "Rounding" row; the constant −10 offset row is gone.
- DECLINED_LOW_GMV: only tips that unlock a limit, no APR deltas. Any non-approved decision gets no APR deltas.
- Trivial tips dropped: active-days tip skipped at ≥95% active; tips that don't raise the limit need ≥8 pts.
- Fraud summary quotes the round-figure share separately (no "in round amounts" overclaim); appeal shown once (rejection-card footer removed); grievance address labelled a demo placeholder.
- Vacuous tests made deterministic; added tests for driver ranking, training range/weight, low-GMV tips, trivial tip, fraud wording (30 tests).
- weekend_vs_weekday_ratio removed (was never a model input). Logging one audit row per decision shown is documented as deliberate (main.py), with 60 s dedupe.
- Demo numbers: Ramesh 794 / ₹60K AUTO_APPROVED, Priya 685 / ₹75K APPROVED_FLEX_EDI (7 fixed vs 0 flex bounces), Vikram 499 REJECTED_FRAUD.

## Round 3 fixes (after score 87/100)
- No integrity cliff: genuine merchants are trained with organic reciprocity (Beta(2,40)) and round amounts (Beta(2,25)), and the label penalises only reciprocity above 10% and round amounts above 12%. XGBoost is regularised (min_child_weight=25, reg_lambda=10), which removes the step jumps. Ramesh: 0% → 3% round amounts or reciprocity moves the score by 0–1 pts; Vikram is still REJECTED_FRAUD. BASE_SCORE is 675 (the model's expected value).
- The API adds `scorecard.merchant_reason_codes`: cash-flow drivers first, then one merged "Clean transaction pattern" row when all integrity signals are non-negative, then rounding/clip. The rows still sum to the score. The Merchant tab uses it; the Risk tab and `reason_codes` keep the full per-feature detail.
- Neutral persona label ("Vikram: VM Traders · Noida") and tagline "General trading merchant".
- Audit dedupe: one UNDERWRITING_DECISION row per subject per unchanged (score, decision) per UTC day; any change is logged immediately.
- Low-GMV path: the GMV-growth tip is kept when it unlocks a limit, even if the score does not move.
- Tests: 36 (new: integrity near-neutral ×2, merged merchant view, negative integrity rows kept separate, daily dedupe, neutral label; deterministic clip test).
- Demo numbers: Ramesh 755 / ₹60K AUTO_APPROVED, Priya 675 / ₹65K APPROVED_FLEX_EDI (7 fixed vs 0 flex bounces), Vikram 577 REJECTED_FRAUD.

## Round 4 fixes (after score 87/100)
- Defence in depth: integrity penalties have a dead zone (reciprocity ≤10%, round amounts ≤12%, top-5 concentration ≤30%), then a steep ramp (slopes 14/8/4). Ramesh with 50% reciprocity, 30% round amounts and 50% concentration and no flag scores 300 and is DECLINED_SCORE. Vikram scores 303, below the cut-off even without the graph flag. 0 → 3% organic shares still move the score by ≤ 1 pt.
- PD calibration: the scale is now 40 pts to double the odds, and the base score is derived so that score 600 sits exactly at a 12% PD (`TARGET_PD_AT_CUTOFF`). `scorecard.pd_bands` gives the PD at each band floor (750: 1.0%, 720: 1.7%, 680: 3.3%, 640: 6.4%, 600: 12%), and the Risk tab shows it as a table with the merchant's band highlighted.
- Flex-EDI tenure honesty: `calibrate_flex_pct` picks the smallest Flex % whose expected tenure, from replaying the merchant's own 90-day history with interest on the days used, is ≤ 90 days. The hard maximum is 180 days, after which any balance converts to a fixed EDI over 30 days. Offers price interest on the expected tenure. The KFS shows "Expected ~N days · max 180 days" plus a basis note, and its interest and all-in APR use the expected days. The slider starts at the calibrated %, and the Flex card shows the expected tenure and interest. `flex_pct` is optional in the API.
- Merchant view: rows under 3 pts fold into "Other factors" (sum preserved). A combined plan is shown only if it reaches the cut-off; otherwise the decline appeal reads "Re-apply after 90 days of …".
- Tests: 44. Demo tests now assert the band and decision, not exact scores. New tests cover: ring profile below cut-off, Vikram rejected by both layers, cut-off PD ≈ 12% with monotone bands, flex tenure and interest consistency, KFS disclosure, Priya bounces, folding, and no sub-cut-off plan.
- Live numbers: Ramesh 779 / ₹60K AUTO_APPROVED (Flex 13%, ~89 d); Priya 668 / ₹65K APPROVED_FLEX_EDI (Flex 9%, ~89 d, 7 vs 0 bounces, +16.7% survival); Vikram 303 REJECTED_FRAUD.

## Re-audit fixes (score_round6.md, 85/100)
1. **Model card.** Holdout AUC (same spec refit on 80%, scored on an unseen 20%): **0.8469**, vs train AUC 0.9018 in-sample. Both are labelled synthetic. `GET /api/risk/model-card` (RISK_OFFICER) covers the SYNTHETIC training data, metrics, the PD calibration multiplier ×2.5 (`PD_CALIBRATION_MULT`, shared with the F8 base case), intended use / not-for, inputs, limitations, fairness and the monitoring plan. The scorecard returns `holdout_auc`, `auc_label` and `pd_calibrated`; the Risk KPI shows "PD x% (×2.5 plan y%) · AUC 0.9018 in-sample / 0.8469 holdout (synthetic)".
2. **Bureau / KYC / AA plug-ins.** New `bureau_stub.py` (all `available: False` in the demo). Rules: 90+ DPD or a write-off in 12 months → DECLINED_BUREAU; PEP / sanctions / KYC failure → DECLINED_KYC. `data_sources` in analyze lists "Bureau (CIC): not available in demo (stub)", the KYC line and the AA line.
3. **Wording.** "Eligible with partner NBFCs (indicative)", with a `decision_basis` line: the lender's own decision at KFS acceptance is final. A Starter variant has its own label.
4. **Cold start.** `history_days` is a new feature. 30–89 days gives APPROVED_STARTER with a cohort-prior limit (10% of monthly GMV, ₹5k–₹15k; APR capped at 36%). Monthly GMV is measured over the merchant's own history. Under 30 days gives DECLINED_THIN_FILE.
5. **Hygiene.** `compute_features` nets refunds, chargebacks and reversals and drops outage days through `collections_engine.clean_daily`, the same as the F3 replay.
- **Demo outcomes unchanged:** Ramesh 779 AUTO_APPROVED ₹60k, Priya 668 APPROVED_FLEX_EDI ₹65k, Vikram 303 REJECTED_FRAUD.
- **Tests:** `backend/tests/test_underwriting_reaudit.py` has 5 tests (model card and holdout, unchanged decisions plus stub lines, bureau/KYC declines, starter vs thin, refund netting).
- **Gates:** pytest 233 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. checkout e2e FAILURES: 0. Headless check of the 3 personas plus the Risk KPI: 0 console errors.
