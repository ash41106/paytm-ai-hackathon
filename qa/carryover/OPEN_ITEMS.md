# Items carried over from passed features (fix when the owning feature is worked on)
- [F5 KFS/multi-lender] `kfs_engine.py:39-41`: the seasonal lender lowers the bar to 580 and multiplies the limit by 1.21 (Priya is offered ₹80K vs her ₹65K policy limit). Cap offers at the policy limit and the 600 cut-off.
- [F1 polish] `scorecard_ml.py _synthetic`: step cliffs inside the fraud-signal no-penalty zone (round 3%→10% costs -22; reciprocity 15%→20% costs -102). Smooth them.
- [F1 polish] Show "Clean transaction pattern" as a pass check; explain or re-anchor the base score of 596.
- [F3 Flex-EDI] Ramesh's default Flex 13% (₹710/day) costs more than his fixed EDI (₹704/day).
- [F2 polish] Tile 3's hint says "tests the line cap", but after loan 1 the Hospital bill is declined on FOIR (40%); fix the hint copy.
- [F2 polish / App] The Merchant/Risk Officer role toggle still shows on the Checkout tab, where it does nothing.
- [F2 polish] The leftover balance of ₹500 is thin; base it on days-to-payday × average daily spend, or state "₹500 kept for daily spends" in the KFS.
- [F2 polish] Amortisation assumes past-due instalments were paid; a missed EMI frees line it shouldn't. Document or model it.
- [F7 Security] RBAC trusts the client-sent X-Role header (`security.py:58`), and the UI itself sends RISK_OFFICER for reset (`client.ts:61`). Use real auth (signed demo tokens / session) or document the limitation clearly.
- [F2 tests] e2e script: replace fixed sleeps with waits; add consent-sync and Merchant-tab checks.

## From F3 round 3 (passed at 90)
- Expected loss shows 0 while the out-of-sample check misses: add a slow-period stress to the bootstrap.
- KFS worst-case APR is lower than expected: lead with total payable and explain why.
- Headline card and slider price different lenders: let the slider pick the lender.

## From F4 round 4 (passed at 92)
- Tie the review resolver to a logged-in identity (F7) and add a second-reviewer rule above Rs 1 lakh.
- Report review outcomes (referral rate, % cleared, time to resolve).
- Add a demo persona or toggle that triggers a review, to show the under-review card.

## From F6 round 5 (passed at 93)
- Bridge KFS label: "43 days" should read as 43 days in total.
- When expected sales cover the payments, show "no loan needed, standby bridge up to Rs X" instead of a Rs 0 offer.

## From F7 round 3 (passed at 92)
- Lockout can be used as a DoS: key the lock by username and IP, or use progressive delays. In production, use OIDC or the Paytm app session.

## From F8 round 3 (passed at 90)
- Use one "net per loan" definition (scoring cost included or excluded) and label it.
- Replace "return on DLG capital" with the DLG top-up cash needed.

## From F9 round 3 (passed at 92)
- Label the ladder on-time stat as "modelled collections".
- Make the what-if score default to the current score.
