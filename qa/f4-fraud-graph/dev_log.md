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

## Round 2 fixes (score_round2.md, 85/100: items 1–4, plus the dead code and the B2B REFER from item 5)
1. **REFER holds the decision.** The decision becomes `PENDING_REVIEW`: limit 0, no APR, every offer ineligible ("Under manual risk review"), and KFS accept returns 409. The analyze call writes an audit row `FRAUD_REFER` and opens one case in the new `review_queue` table. The partial unique index allows only one OPEN case per merchant, so repeat analyze calls add nothing. A RISK_OFFICER can read the queue at `GET /api/risk/review-queue`.
2. **Multi-window reciprocity** (3, 7 and 30 days). The score bands returns by speed (weights 1.0, 0.6, 0.3). The signal fires at 7d ≥ 25% or 30d ≥ 35%, and `reciprocity_by_window` is returned. A ring with a 4, 6 or 10-day delay is still REFER or BLOCK.
3. **Truncated loop search forces REFER**, with reason code FG05_INCOMPLETE. Two-way counterparties are always kept in the ego-net before the volume cap, so decoy padding cannot push them out.
4. **On-us handles** now include @ptyes, @ptaxis, @pthdfc and @ptsbi. All of a merchant's handles and QRs can be merged into one node (`my_handles`, or `handles` in the persona data).
5. **Clean-up:** the dead `_is_round` and `_on_us` are replaced by one `_round_mask`. `return_flow_ratio` now uses the 30-day windowed value. REFER needs 2 signals, or a score ≥ 40 with a signal other than concentration, so a B2B merchant whose only signal is concentration stays CLEAR.
- **Demo outcomes:** Ramesh 0.0 CLEAR (score 779, approved), Priya 0.5 CLEAR (668, approved), Vikram 82.0 BLOCK (303, REJECTED_FRAUD).
- **Gates:** pytest 159 passed (20 F4 tests). `npm run build` OK. smoke on :8100 FAILURES: 0. Headless check of the Risk view for 3 personas: 0 console errors.

## Round 3 fixes (score_round3.md, 89/100: items 1–3, plus the multi-QR merge test)
1. **Review workflow.** `POST /api/risk/review-queue/{id}/resolve` (RISK_OFFICER only) takes `{outcome: CLEAR|DECLINE, note 10–500 chars, reviewer}`. It returns 403 for MERCHANT, 404 for an unknown case, 409 if the case is already resolved, and 422 for a short note.
   - Outcomes are stored in the new `review_outcomes` table (a label for future weight validation) and audited as `FRAUD_REVIEW_RESOLVED`.
   - `main._with_review` applies the outcome: CLEAR releases the hold (normal credit decision) and DECLINE gives REJECTED_FRAUD. It applies only for the same model version and evidence score as the reviewed case, so new evidence re-opens review and a BLOCK is never overridden.
   - The queue response adds `due_at` (2 working days), `age_hours`, `sla_breached` and an open/overdue count.
   - The Risk view has a "Fraud review queue" panel with Clear/Decline buttons and a required note.
2. **MerchantView** has a PENDING_REVIEW card: "Under review: decision within 2 working days", the reasons, the review path and the GRO / Ombudsman contact.
3. **Real REFER test:** Priya's real transactions plus 2-day round-trips with 3 on-us partners give an engine REFER (score 50.8). The queued case stores `FG01…` reason codes, and resolving it releases the hold.
4. **Multi-QR test:** a loop closed through a second QR (`ramesh.qr2@ptyes`) is detected only when the QR is merged through the persona's `handles`.
- **Demo outcomes unchanged:** Ramesh CLEAR 779, Priya CLEAR 668, Vikram BLOCK 82 / 303 REJECTED_FRAUD.
- **Gates:** pytest 163 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. Headless check of the Risk view (queue panel present) for 3 personas: 0 console errors.
