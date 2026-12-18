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
