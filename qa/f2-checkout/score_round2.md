# F2 Moment-of-need checkout credit: score, round 2

Test setup: an isolated backend on :8100 (PULSE_DB_PATH=test_f2r2.db, now deleted) and a UI on :5180 started with --bypass-lock. Both were stopped by PID; :8000 and :5173 were never touched.

## Independent verification

- **APR (XIRR):** I recomputed it from `offer.cash_flows` with my own bisection: **19.54%**, which matches the engine's 19.54%. The flows are −12,000 and +4,000 on day 0, then 4,060 on 2027-01-02 and 4,060 on 2027-02-02. The fee is included and the NPV at 0% is +120 (the fee). The headline, the KFS and the UI all show the same APR. The "0% interest" badge is gone.
- **Need detection and shortfall financing:** a ₹1,850 bill gives NOT_NEEDED with no fee. For ₹12,000, day-0 = 4,000 and credit = 8,000. For Hospital after a reset, day-0 = 4,800, the whole balance, so the day-0 part is always ≤ balance.
- **Exposure and concurrency:** after accepting Electricity, the balance is 800 and the line is ₹19,500 free of ₹27,500. Flight and Hospital are then DECLINED on FOIR, with reasons and LONGER_SPLIT counter-offers (Pay in 5 and Pay in 6). Six parallel Hospital accepts gave **1×200 and 5×409**.
- **Accept:** without `kfs_acknowledged` it returns 422. With it, the loan is SANCTIONED with a loan_id and the cooling-off date. Repeating with the same idempotency key returns `idempotent_replay: true`.
- **Tests and gates:** pytest gives 71 passed (27 F2). The tests cover the XIRR reference, NOT_NEEDED, exposure, concurrency, consent, 422 validation, idempotency, and programmatic late-payer and irregular-salary profiles. This is good coverage.
- **Headless UI:** all 4 bills auto-evaluate, with **no Evaluate button**. Bills 1–3 show an offer and ₹1,850 shows the not-needed panel. Confirm is disabled until the KFS box is ticked, and the loan id appears after accept. After that, the Flight bill is declined with a counter-offer, and choosing Pay in 5 produces an offer. Reset restores the offer. **0 console errors.**

| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 22 | XIRR, shortfall-only financing, FOIR with existing EMIs and the aggregate line are all right. Gaps: outstanding principal never amortises, and there is no liquidity floor (after 2 loans Arjun is left with ₹800, or ₹0 after Hospital, until salary). |
| Problem-statement fit | 25 | 22 | Who and Moment are explicit, the line is pre-approved, the offer appears by itself at the shortfall, and acceptance is 1 tap plus the KFS. It answers the bullet well. |
| Robustness and security | 15 | 12 | Consent, idempotency, the lock-based concurrency control and the masked audit are good. `/api/checkout/reset` needs no consent or role, so anyone can wipe loans (it works even with consent revoked). |
| UX and demo value | 20 | 16 | Strong overall, but there are clarity issues for judges (see below). |
| Code quality and tests | 15 | 13 | The engine is pure, constants are named and the tests are meaningful. main.py's accept handler is long, and the UI has no test. |
| **Total** | 100 | **85** | |

## Demo clarity (the coordinator's question)

- **Order dependence is only partly clear.** The "Exposure" card shows the used amount, the EMIs and the open loan id. But nothing tells the judge "the next bill is now evaluated against your existing loan". Seen cold, a decline straight after an approval looks like a bug.
- **The ₹1,850 card is ambiguous.** Its tile reads just "BESCOM ₹1,850", because the `title.split(' ·')[0]` at `CheckoutCreditView.tsx:208` strips "regular month". It is indistinguishable from the "BESCOM ₹12,000" tile.
- **The header contradicts the tab.** It still shows the merchant persona "Ramesh" with "Consent Missing · Grant" while the consumer tab is active, and Arjun's consent is granted.

## Remaining fixes, in priority order

1. `frontend/src/components/CheckoutCreditView.tsx:208` should show a distinct label on the ₹1,850 tile ("BESCOM · routine, balance covers it"), and the tiles could carry a small "no credit needed" or "credit" hint.
2. `CheckoutCreditView.tsx` (offer and decline area, around lines 118–184): when `pre.exposure.open_loans > 0`, show a banner such as "Evaluated against 1 open Pay-in-3 loan (₹8,000, EMI ₹4,060). Reset demo to start fresh". Number the demo order on the tiles (1→2→3).
3. `frontend/src/App.tsx` (header, around line 22 and the persona selector): on the Checkout tab, show Arjun and his consent state, or hide the merchant persona and consent pill.
4. `backend/main.py:313` (`checkout_reset`): require consent or an admin or demo role, or `PULSE_DEMO=1`. At the moment it is an unauthenticated destructive endpoint.
5. `backend/checkout_engine.py:144`: add a residual-balance floor, for example keeping min(₹1,000, 20% of balance) after the day-0 payment, or count days until salary. Leaving ₹0 in the account two weeks before payday is poor affordability practice.
6. `checkout_engine.py:132`: outstanding principal should amortise by the dated schedule (it is static now). This is minor in the demo window, but it is wrong for a ledger.
7. Add a UI e2e or component test for the auto-offer, the KFS gating and the counter-offer path. The headless script used here could be committed as `frontend/e2e`.
