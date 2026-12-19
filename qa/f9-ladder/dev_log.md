# F9 Credit Limit Ladder dev log

## Round 1 build
**Product.** A transparent, earned step-up so merchants keep using (and trusting) the credit. New `backend/ladder_engine.py`.
- Rungs are uplifts on the merchant's base policy limit:
  - **Entry** ×1.00: the approved limit, the same as the offers.
  - **Trusted** ×1.15: 4 on-time Flex weeks + Soundbox active ≥ 24/30.
  - **Proven** ×1.30: 8 weeks + sales growth ≥ 0% (last 30 vs prior 30 days) + active ≥ 26/30.
  - **Anchor** ×1.50: 12 weeks + growth ≥ 5% + score ≥ 720.
- Every rung respects the policy, affordability and economics: ≤ 38% of monthly GMV (top policy band), ≤ ₹5 lakh, Flex affordability (repays within 180 days at 15% on 20%-lower sales), and F8 economics (annual net ≥ 0 at that ticket, base case). Amounts are rounded down to ₹5k, and the binding cap is reported (`capped_by`).
- An on-time week comes from the real Flex collections ledger (F3): money collected, no backup-mandate trigger, carry ≤ 2 × the carry trigger.
- **Freeze** (no step-up): fraud review, a missed week in the last 2, or a forecast crunch larger than the limit.
- **Downgrade** by one rung: 2+ missed weeks in the last 8, or a bureau 90+ DPD flag.
- Everything is explained: the next rung, its exact criteria with current/target/progress, and a headline such as "4 more week(s) of on-time repayment → ₹70,000 (Trusted)".

**API.** `GET /api/merchant/{id}/ladder` (owner/staff, consent) and `GET /api/risk/ladder-policy` (RISK_OFFICER).

**UI.** `LadderCard` in the Merchant tab (stepper, headline, criteria progress bars, rules, signals). A Risk "Credit Limit Ladder policy" table with the caps and freeze/downgrade rules.

**Demo.**
- Ramesh: Entry ₹60k, already at the 38%-of-GMV ceiling, so the card says the next rung grows with sales.
- Priya: Entry ₹65k → Trusted ₹70k → Proven ₹80k → Anchor ₹95k, "4 more week(s) of on-time repayment → ₹70,000". After the modelled collections run, the streak comes from the ledger.
- Vikram: not eligible.

**Carry-over polish.**
- **F4:** `POST /api/risk/demo/force-review` (demo only, RISK_OFFICER, audited) forces a REFER so the under-review card can be shown live; it never softens a BLOCK. Risk-tab buttons: "Demo: send to review" / "Clear demo review".
- **F6:**
  - Standby wording: "No loan needed: your expected sales cover the payments. Standby bridge up to ₹X if sales stay slow", with a "Standby bridge" badge.
  - The Bridge KFS scenario now reads "(expected; days in total)".
- **F8:**
  - One "net per loan" definition: annual net ÷ loans after pool DLG, cost to serve and allocated scoring (₹167 at base). The break-even loss rate is solved on the same net.
  - "Return on DLG capital" is replaced by the DLG cash Paytm posts: a deposit of ₹8.89 Cr plus a ₹21.08 Cr/yr top-up.

**Tests.** `backend/tests/test_ladder.py` has 12 tests: rung amounts and headline, caps (GMV share, ₹5 lakh, affordability/economics), freeze/downgrade, not-eligible, the ledger week judgement, endpoints and the policy table with RBAC, ladder progress from real collections, the F4 toggle and the F6 standby wording. test_unit_economics now covers the single net definition and DLG cash.

**Gates.** pytest 242 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. checkout e2e FAILURES: 0. Headless check: ladder for 3 personas, policy table, demo review toggle → under-review card → clear, Profit DLG cash KPI; 0 console errors.

## Round 2 fixes (score_round1.md, 78/100: items 1–7)
1. **Pause.** Any forecast crunch, a 30-day run-rate more than 20% below the 90-day average, a fraud review, or a missed week in the last 2 → status PAUSED: "Paused while sales recover; progress saved (N on-time week(s) kept). Why: …". Priya is PAUSED (crunch, and 59% below average).
2. **Cap basis.** A rung's amount = the score band it requires (Trusted: one band up, Proven: two, Anchor: 750+) × its share (≤ 38%) × min(90-day average, 30-day run-rate) monthly sales, ≤ ₹5 lakh. A rung never exceeds the band the merchant's score qualifies for, and never shows less than the approved limit. The binding cap is listed.
3. **Behaviour signal.** An on-time week means ≥ 90% of the expected weekly repayment from the F3 plan (avg flex deduction × 7) AND the carry-forward balance did not rise during the week. Each week reports its progress % and carry start/end.
4. **Growth.** Seasonal merchants (volatility > 0.6) do not use growth at all, because 90 days cannot separate season from trend; the score band decides instead. Non-seasonal merchants use last-30 vs prior-30 days.
5. **Economics gate** is the F8 CFO plan (PD ×3, LGD 70%, no Flex credit): annual net ≥ 0 at the rung's ticket.
6. **Downgrade** applies to the NEXT draw only, never to a drawn balance. This is stated in the headline, the rules, the card and the Risk policy note.
7. **Tests** (`tests/test_ladder.py`, 12): band × conservative basis amounts and headline; rungs within the band and run-rate cap; the CFO/affordability gate; a declining merchant is paused with progress saved (plus crunch, review, missed week); downgrade = next draw; seasonal growth never passes Proven while non-seasonal negative growth blocks it; the on-time week vs the expected schedule and carry trend; endpoints (Ramesh ACTIVE ₹60k, Priya PAUSED); progress from real collections; the F4 toggle; the F6 standby wording.
- **UI fix.** LadderCard renders only when the analysis belongs to the selected merchant. This removed two stray 403s on a fresh DB during persona switches.
- **Gates:** pytest 245 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. checkout e2e FAILURES: 0. Fresh-DB headless check of the 3 personas plus the Risk policy table and the demo-review toggle: 0 console errors.
