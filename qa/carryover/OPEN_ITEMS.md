# Items carried over from passed features: status
Legend: **DONE** (where) · **ROADMAP** (documented, not built; see HANDOVER §8)

- [F5 KFS/multi-lender] Seasonal lender lowers the bar to 580 and multiplies the limit. **DONE**: `kfs_engine.offer_menu` caps principal at the policy limit and cut-offs at ≥ 600; the larger amount is only a `counter_offer` needing the lender's own approval (F5 round 1, `tests/test_kfs.py`).
- [F1 polish] Step cliffs inside the fraud-signal no-penalty zone of the synthetic training set. **ROADMAP**: smoothing changes the trained model and every demo score; to be redone on real labelled data (model card lists it under limitations).
- [F1 polish] Show "Clean transaction pattern" as a pass check; explain the base score of 596. **ROADMAP** (copy): the base score anchor is explained in `scorecard_ml.Scorecard.__init__` and the Risk view shows "Base 596 + Σ factors = score".
- [F3 Flex-EDI] Ramesh's default Flex costs more per day than his fixed EDI. **DONE**: calibration picks the largest % whose tenure ≥ the stated tenure, so avg/day ≤ EDI (`flex_edi_engine.calibrate`; Ramesh ₹693.60 vs ₹700.92 in `docs/demo_numbers.md`).
- [F2 polish] Tile 3 hint "tests the line cap". **DONE**: now "tests affordability (FOIR) and the line cap after earlier loans" (`CheckoutCreditView.tsx`, also the demo-order line).
- [F2 polish / App] The Merchant/Risk Officer toggle shows on the Checkout tab. **DONE**: hidden on the Checkout tab (`App.tsx`).
- [F2 polish] ₹500 leftover balance is thin. **DONE (disclosed)**: the checkout KFS states `balance_kept_for_you_inr`; the reserve rule min(₹500, 20% of balance) is documented in HANDOVER §4. Basing it on days-to-payday × spend is **ROADMAP**.
- [F2 polish] Amortisation assumes past-due instalments were paid. **ROADMAP**: needs the lender's repayment feed; until then the outstanding uses the dated schedule (documented in `checkout_engine.outstanding_principal`).
- [F7 Security] RBAC trusted the X-Role header. **DONE**: signed JWTs, X-Role ignored, object-level ownership, maker-checker resets (F7, `tests/test_security.py`).
- [F2 tests] e2e fixed sleeps → waits; consent-sync and Merchant-tab checks. **ROADMAP** (test hygiene); the e2e script passes reliably, and the Merchant tab is covered by the headless tour/persona scripts.

## From F3 round 3 (passed at 90)
- Expected loss 0 while out-of-sample misses: slow-period stress. **DONE**: half the bootstrap paths include a 30-day slow period (`flex_edi_engine.expected_loss`, F5 round 2).
- KFS worst-case APR lower than expected: lead with total payable. **DONE**: scenario table leads with total payable + note (`kfs_engine` scenario_note, `FlexParts.ScenarioTable`).
- Headline card and slider price different lenders. **DONE**: one priced lender (`priced_lender_id`) + lender picker (F5 round 2).

## From F4 round 4 (passed at 92)
- Reviewer tied to a logged-in identity + second reviewer above ₹1 lakh. **DONE**: reviewer = token `sub`, 4-eyes CLEAR above ₹1 lakh exposure (F7, `main.risk_review_resolve`).
- Report review outcomes (referral rate, % cleared, time to resolve). **DONE**: `stats` in `GET /api/risk/review-queue` (`database.review_stats`), shown in the Risk view review panel; `tests/test_fraud_graph.py::test_review_queue_outcome_stats`.
- Demo toggle that triggers a review. **DONE**: `POST /api/risk/demo/force-review` + Risk-view buttons (F9 round 1).

## From F6 round 5 (passed at 93)
- Bridge KFS "43 days" → "in total". **DONE**: scenario label "(expected; days in total)".
- "No loan needed, standby bridge up to ₹X". **DONE**: `forecast_engine.offer_plan` headline + "Standby bridge" badge.

## From F7 round 3 (passed at 92)
- Lockout usable as a DoS. **DONE**: throttle keyed on username + client IP with a progressive delay (2, 4, 8 … s, max 15 min, 429 + Retry-After), never a global account lock (`database.login_failed`, `tests/test_security.py::test_login_throttle_per_username_and_ip_progressive`). OIDC / app session: **ROADMAP**.

## From F8 round 3 (passed at 90)
- One "net per loan" definition. **DONE**: annual net ÷ loans after pool DLG, cost to serve and allocated scoring, labelled (`unit_economics`, F9 round 1).
- DLG top-up cash instead of return on DLG capital. **DONE**: `dlg_deposit_cash_cr` + `dlg_topup_cash_cr`.

## From F9 round 3 (passed at 92)
- Label the ladder on-time stat "modelled collections". **DONE** (`LadderCard.tsx`).
- What-if score defaults to the current score. **DONE** (`LadderCard.tsx`, `score0`).
