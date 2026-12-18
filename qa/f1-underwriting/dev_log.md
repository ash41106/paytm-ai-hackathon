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
