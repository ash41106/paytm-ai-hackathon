# Overall audit dev log

## Round 1 fixes (score_round1.md, 85/100)
1. **One source of numbers.** New `scripts/gen_numbers.py` logs in with the demo personas, grants their own consent and reads every figure from the LIVE API (analyze, KFS for every eligible lender, forecast/Bridge, ladder, checkout ×3, economics). It writes `docs/demo_numbers.md` stamped with the as-of date, the API and the model version. Generated with `PULSE_DEMO_DATE=2026-12-19`.
   - HANDOVER §4 is rewritten from it and points to it as the source of truth.
   - README personas and the demo script are rewritten from it.
   - Stale claims removed: Vikram 85/100 / 36 loops / −113 pts → 82/100 BLOCK, 4 time-ordered loops; "0.3 ms" → a few ms (claim < 150 ms); "floor and cap" → carry trigger with no penalty; ₹188 → ₹167 net per loan; score 784 → 779.
2. **Demo tour.** "▶ Demo tour" in the tab bar opens `components/DemoTour.tsx`, a 6-step stepper. Each step switches persona, role and tab, scrolls to the evidence and shows a one-line narration:
   - Priya crunch → ₹36k Bridge
   - Flex vs Fixed (7 → 0 bounces, total cost)
   - Ramesh ladder what-if
   - Vikram BLOCK + review queue (Risk Officer)
   - Arjun checkout
   - honest Profit
   Verified headless: each step shows its evidence element, with 0 console errors.
3. **PITCH rewritten around the trust story,** every number from `docs/demo_numbers.md`: Flex-EDI + Trust Charter, the no-fee Bridge with the honest repayment estimate, the ladder (pauses, never punishes), the hash-bound KFS, the review queue with maker-checker, JWT auth / ownership / principal-only consent, and honest unit economics (₹167/loan, ≈ ₹5.2 Cr base, CFO plan about break-even, levers). Synthetic training data and the stubs are stated.
4. **Clock dependency.** The remaining wall-clock reads were the DB timestamps (`database._now`) and the nudge quiet-hours hour in `main._offer_plan`. Both now use `data_generator.now_utc()`: the pinned `PULSE_DEMO_DATE` combined with the real time of day, so ordering, lockouts and TTLs still work. Token issuance keeps real epoch time. Finding: the KFS/F3 numbers depend on the as-of DATE because the weekday pattern of the seeded series moves (e.g. Ramesh 27.86%/92 days on 12-18 vs 27.94%/91 days on 12-19). Always pin the date; the generated file records it.
5. **F9 polish.** The ladder on-time stat is labelled "modelled collections (F3 ledger)", and the what-if score slider now starts at the merchant's current score.
- **Gates:** pytest 247 passed. `npm run build` OK. smoke on :8100 (PULSE_DEMO_DATE=2026-12-19) FAILURES: 0. checkout e2e FAILURES: 0. Headless tour: 6/6 steps with evidence and 0 console errors.
