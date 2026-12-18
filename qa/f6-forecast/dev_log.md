# F6 Forecast and proactive offer dev log

## Round 1 fixes (score_round1.md, 61/100)
1. **Crunch on committed outflows** (new `backend/forecast_engine.py`). The balance path is opening cash + P20 sales − committed recurring outflows, where committed outflows are payees paid ≥ 4 times, projected on their weekday (weekly) or day of month (monthly) at the median amount. A crunch means the balance goes below 0. The gap is what restores a 2-day buffer at the low point, rounded up to ₹100. Opening cash is the last 7 days of net UPI inflow; the bank balance is not visible, and the output says so.
2. **Calibrated bands.** A rolling-origin backtest (11 origins, 14-day horizon) gives the WAPE and the empirical P10, P20 and P90 ratios. Bands are P10–P90, and the cash model uses P20. The Risk view shows "Historical accuracy: WAPE x%, band coverage y%". `GET /api/forecast/{id}/backtest` (RISK_OFFICER).
3. **Festival calendar.** National 2026–27 dates with a ±3-day window. The uplift is measured on the merchant's own history (shrunk 50%, clamped 0.8–1.5), and bands are widened ×1.5 in festival windows. Christmas and New Year fall in the current horizon.
4. **Right-sized, right-timed offer.** The amount is the gap rounded up to ₹1,000, at least ₹5,000 and at most the limit. The repayment days come from the Flex engine's own replay. The wording is "Pre-approved working-capital loan with Flex-EDI"; "credit line" is gone. "View KFS for ₹X" pre-fills the KFS (`amount` query param and `amount_inr` on accept, bound by the hash).
   - The default KFS Flex % steps down if needed to stay within the 36% all-in cap. A tiny, fast-repaid ticket with a fixed fee is refused with 409 rather than hidden.
   - Suppression: NO_CRUNCH, NOT_ELIGIBLE, ACTIVE_LOAN, TOO_SOON_TO_FUND (< 4 days). The frequency cap and a missing nudge consent only mute push and voice; the in-app card still shows.
5. **Nudge plumbing.** A separate `CREDIT_OFFER_NUDGE` consent (its own table and endpoints, audited) is required for the Hindi Soundbox voice line; without it the nudge is in-app only.
   - Timing: sent T−2 days before the crunch at 10:00 IST, with quiet hours 21:00–09:00 (deferred). At most 1 nudge per 14 days, and the opt-out text is included.
   - `POST /api/merchant/{id}/nudge/schedule` (RISK_OFFICER) is idempotent per crunch window and writes an audit row `NUDGE_SCHEDULED`.
6. **Cold start and hygiene.** With fewer than 30 days of history there is no forecast (message: "cohort prior"). Outage days are treated as missing, not ₹0.
7. **Tests:** `backend/tests/test_forecast.py` has 19 tests: no crunch on a stable series, a crunch on an engineered dip with a committed restock, band coverage ≥ 70% with WAPE < 20%, cold start, outage days, festival widening, the demo personas, right-sizing and wording, each suppression rule, no-consent and quiet hours, endpoints (RBAC, backtest, consent, idempotent schedule), the KFS amount pre-fill, and Priya's offer matching her KFS.

**Demo numbers.** Ramesh: no crunch (WAPE 12.8%), so no offer. Priya: crunch in 5 days (weekly restock ~₹31,400 vs off-season sales, WAPE 109.5%) → offer ₹60,000, ~82 days, at SMFG. Vikram: rejected, so no offer.

**HANDOVER section 4** is refreshed with the F3 numbers for the priced lenders (Ramesh at Hero 20.84%, Priya at SMFG 25.78%, list 28.78%), as listed in qa/f5-kfs/score_round3.md.

**Gates:** pytest 191 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. checkout e2e FAILURES: 0. Headless check of the 3 personas (offer card, KFS pre-fill ₹60,000, Risk backtest line): 0 console errors.
