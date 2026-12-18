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
