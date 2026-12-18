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

## Round 2 fixes (score_round2.md, 84/100: items 1–4, plus outcome logging)
1. **Offer sizing.** The forecast now returns `gap_point_inr` (expected path) and `gap_p20_inr` (cautious path). The default offer is the expected gap, and the slow-sales gap is the upper option ("up to ₹X if sales stay slow"); both are capped at the limit.
   - A fixed fee on a short loan can breach the 36% all-in cap. `fit_fn` therefore picks the cheapest eligible lender and the highest Flex % that stays within the cap. If none fits, the amount is stepped up by ₹1,000 (never past the upper option) and the card explains the minimum ticket. If nothing fits, the offer is suppressed with NO_COMPLIANT_PRICING.
   - Priya: expected gap ₹35,800 → ₹42,000 at SMFG (Flex 5%), upper option ₹60,000.
2. **Bridge.** The offer adds `bridge`: repay by a week after the crunch low point (Priya 2027-01-05, ~18 days), free, interest for the days used (shown), and the one-time fee is stated.
3. **Opening cash.** The card shows the assumption (₹8,192 = last 7 days of net UPI inflow). A "My bank balance" input calls the new `GET /api/merchant/{id}/forecast?opening_cash=` (consent required, 0–₹1 crore, 422 if negative), which recomputes the crunch and the offer. With ₹2,00,000, Priya has no crunch and no offer.
4. **Delivery fields.** `delivery.scheduled_at` is a single ISO timestamp (e.g. 2026-12-20T10:00:00+05:30). It moves to the next day if today's 10:00 slot has passed, and `quiet_hours_now` is reported separately.
5. **Outcomes.** A new `nudge_outcomes` table. KFS accept auto-marks the merchant's latest nudge (within 14 days) as taken up. `POST /api/risk/nudges/{id}/outcome` records whether the crunch happened. `GET /api/risk/nudges` reports the take-up rate and crunch precision, and the Risk view shows the line.
- **Frontend:** a new `ProactiveOfferCard.tsx` (expected/slow toggle, bridge, opening cash plus recalculate, KFS opened for the offer's lender and %).
- **Tests:** test_forecast.py now has 22 tests: the expected-vs-upper sizing for Priya within the limit, the bridge maths and the MIN_OFFER floor, the opening-cash override endpoint, the `scheduled_at` format, and the outcome/precision endpoints.
- **Gates:** pytest 193 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. checkout e2e FAILURES: 0. Headless check: Ramesh and Vikram have no card; Priya's card shows the assumption and the bridge, her KFS opens for ₹42,000, and entering ₹2,00,000 removes the offer. The Risk view shows the nudge-outcome line. 0 console errors.
