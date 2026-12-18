# F4 Fraud graph dev log

## Round 1 fixes (score_round1.md, 71/100)
- `backend/fraud_graph.py` rewritten. The pure `analyze_transactions(df, me, on_us_only=True)` is wrapped by a cache keyed on the data version (txn count + last ts).
  - Refunds, chargebacks and reversals are excluded and netted per counterparty.
  - Reciprocity is the value that round-trips with the same handle within 3 days (FIFO match, both directions), not the whole inflow.
  - Loops count only when they pass through the merchant, are unique by node set, and are time-ordered (each leg within 3 days of the previous one).
  - Loop volume is the thinnest leg of each loop. The round-amount test uses integer paise.
  - Work is bounded: the ego-net has at most 300 nodes, with a cycle budget of 2,000 and a time budget of 0.5 s. A 50k-txn graph takes about 0.3 s (it was 75 s at 200k).
  - On-us only: third-party legs are used only when both handles are @paytm. `data_scope` states this.
  - Decision: CLEAR, REFER (manual review, reason codes FG01–FG04) or BLOCK (score ≥ 75 with ≥ 2 independent signals, or any 3 signals, so jittered amounts are still caught). `is_fraud_flagged` = BLOCK.
  - The versioned `CONFIG` holds the weights, thresholds and a calibration note. The audit row uses `model_version`.
- `security.py`: the token salt fails closed when `PULSE_ENV=production` and `PULSE_TOKEN_SALT` is unset.
- UI: "colluder" → "Loop counterparty (unverified)", a Clear/REFER/BLOCK badge, a data-scope banner, reason codes, a governance line, and "distinct time-ordered loops" wording.
- Numbers: Ramesh 0.0 CLEAR, Priya 0.5 CLEAR, Vikram 82.0 BLOCK (4 loops, reciprocity 39%, 3 signals); Vikram's score is 306 and he stays REJECTED_FRAUD.
- Tests: `backend/tests/test_fraud_graph.py` has 12 tests: refunds are not loops, a trade partner is not blocked, a ±₹7 jittered ring is blocked, a 60-day return is not a loop, third-party-only loops are excluded and loops are unique, thinnest-leg volume, on-us scope, a 50k-txn perf budget under 2 s, the integer round test, cache invalidation, endpoint RBAC/consent/422/token ids, and salt fail-closed.
- Gates: pytest 151 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. Headless check of the Risk view for 3 personas: 0 console errors. Production gaps are in HANDOVER section 8.
