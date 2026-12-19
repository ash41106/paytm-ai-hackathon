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
