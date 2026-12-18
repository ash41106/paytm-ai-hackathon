# F2 Moment-of-need checkout credit: score, round 3

Test setup: an isolated backend on :8100 (test_f2r3.db, now deleted) and a UI on :5180 started with --bypass-lock. Both were stopped by PID.

## Verification

| Item | Result |
|---|---|
| Gates | pytest **79 passed**. `frontend/e2e/checkout.e2e.mjs` against 5180: **18/18 PASS, 0 console errors**. |
| Tiles, order line and exposure banner | Tiles are numbered 1–4 with a "Demo order" line, and the ₹1,850 tile reads "Routine BESCOM bill · covered by balance · no credit". The banner and the "Responsible lending" copy appear after a loan (e2e). **Copy bug:** tile 3's hint says "tests the line cap", but after loan 1 the Hospital bill is declined on **FOIR** (EMIs ₹13,885 > 40% of ₹20,503); the line has ₹19,500 free and needs ₹15,700. |
| Header and consent sync | On Checkout the header shows Arjun and Arjun's pill. Revoking from the header turns the phone back to the "Allow" button; granting in the phone sets the header to "Consent Active" and an offer appears. On Profit, the persona and pill are hidden. |
| Merchant and Risk regression | Both tabs still show the Ramesh/Priya/Vikram switcher and the merchant consent pill. 0 console errors, no regression. Minor: the Merchant/Risk Officer role toggle is still shown on the consumer tab, where it means nothing. |
| Reset protection | A default (MERCHANT) role gets **403**, RISK_OFFICER gets 200, and the reset is audited with `by_role` and `demo_mode`. Caveat: the role is a trusted `X-Role` header (`security.py:58`), and the UI itself sends RISK_OFFICER (`client.ts:61`). The gate is therefore cosmetic against any caller, the same project-wide RBAC limitation F1 has. Acceptable for a demo but it should be stated. |
| Liquidity floor | Day-0 payments: Electricity ₹4,000, leaving ₹800. Flight and Hospital ₹4,300, leaving ₹500. A ₹5,000 bill: ₹1,666.67, leaving ₹3,133. **The ₹500 cap:** min(₹500, 20%) leaves ₹500 for about 2 weeks until salary. That is thin for a ₹55k earner, whose daily UPI spend averages ₹300–600, but it is defensible because the floor is a guaranteed minimum and Arjun keeps paying the bill. ₹1,000, or days-to-payday × average daily discretionary spend, would be more principled. I mark it a minor issue, not a defect. Edge: a ₹4,800 bill gives NOT_NEEDED and leaves ₹0. That is the user's own money, so it is fine, though offering optional credit to protect the floor would be a nice touch. |
| Amortisation | `checkout_engine.py:132-140` is pro rata by dated instalments, and the tests cover full, half and zero outstanding. It assumes every past-due instalment was **paid**: there is no repayment or delinquency ledger, so a missed EMI frees line it should not. Acceptable for the demo; document it. |
| e2e script quality | Good. It uses env-configurable test ids, real asserts, a non-zero exit code and a console-error gate. Weaknesses: fixed `waitForTimeout` sleeps instead of `expect`/`waitFor` (flaky on a slow machine); no check that the declined copy matches the real failing check; no consent revoke/grant sync test; the Merchant and Risk tabs are not covered. |

| Criterion | Pts | Score |
|---|---|---|
| Correctness | 25 | 23 |
| Problem-statement fit | 25 | 23 |
| Robustness and security | 15 | 13 |
| UX and demo value | 20 | 18 |
| Code quality and tests | 15 | 14 |
| **Total** | 100 | **91** |

## Remaining fixes (minor)

1. `frontend/src/components/CheckoutCreditView.tsx` (tile 3 hint): change "tests the line cap" to "tests affordability (FOIR) with an open loan", or derive the hint from the failing check id.
2. `frontend/src/App.tsx`: hide the Merchant/Risk Officer role toggle on the Checkout and Profit tabs.
3. `backend/checkout_engine.py` (`reserve_for`): consider a floor of max(₹500, days-to-payday × average daily discretionary spend), capped at 20% of the balance. At minimum, show "₹500 kept for daily spends until payday" in the KFS line.
4. `checkout_engine.py:132`: name the "assumed repaid on due date" assumption in the docstring and UI. In production, amortise from actual repayments.
5. `frontend/e2e/checkout.e2e.mjs`: replace the fixed sleeps with `locator.waitFor`, and add a consent-sync check and a Merchant-tab smoke check.
6. README: say plainly that `X-Role` is a demo RBAC stand-in for real auth, so the reset gate is not a security boundary.
