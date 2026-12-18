# F2 Checkout credit (Arjun): tester score, round 4 (re-audit with the real-life lens)

Context: F2 scored 91 in round 3, before the real-life lens existed. The API now has JWT auth, IDOR checks and maker-checker resets (F7).

Method: the moment-of-need flow via TestClient with Arjun's own token, `PULSE_DEMO_DATE=2026-12-19`, on a temporary DB (deleted afterwards). pytest: 223 passed.

## Moment-of-need flow (verified)
| Step | Result |
|---|---|
| Preapproved line without consent | 403 (DPDP gate) |
| Consent granted by Arjun's own token → preapproved | Balance ₹4,800, line ₹27,500, next salary 2027-01-01 |
| Ramesh's token reading Arjun | 403 |
| Electricity ₹12,000 | APPROVED: ₹4,000 from balance today, ₹8,000 credit to the biller, fee ₹120, **all-in APR 20.27% (XIRR)**, auto-debits 2 Jan and 2 Feb (the day after salary), cooling-off until 22 Dec, ~2 ms |
| Flight ₹15,500 / Hospital ₹20,000 (fresh) | APPROVED, fee ₹168 / ₹235.50 |
| ₹1,850 bill | NOT_NEEDED (balance covers it, no fee) |
| Accept Electricity with an idempotency key, then replay | 200; replay returns `idempotent_replay: true` |
| Flight after Electricity | DECLINED on FOIR (EMIs ₹11,601 > 40% of ₹21,001 disposable) with a **Pay in 5** counter-offer |
| Amount 0 / −5 / ₹100 crore | 422 |

The flow genuinely does "credit at the right moment": it finances only the shortfall, pays the biller in full, and leaves a reserve.

## Real-life gaps
1. **The checkout KFS is not bound to the acceptance** (`CheckoutAccept` has no `kfs_sha256`). Accept re-evaluates and sanctions whatever the terms are at that moment. F5 fixed exactly this for merchant loans; checkout needs the same (hash of the offer and KFS summary; 409 if it changed).
2. **The idempotency key is optional.** A double tap without a key, when still affordable, creates two loans for one bill. (In my run the second attempt was only stopped by FOIR.) Make the key mandatory from the client, or dedupe on (user, biller reference, amount, day).
3. **No bureau pull and no view of off-Paytm EMIs.** FOIR uses only UPI-observed spends. A real consumer-credit decision must pull the bureau (existing EMIs, DPDs, enquiries) and report the new loan to the CICs. Even a stub input that feeds FOIR would show where it plugs in.
4. **Mandate setup is not modelled.** "Auto-debit the day after salary" needs a UPI-Autopay (or e-NACH) mandate created at checkout. That is an extra step (UPI PIN) in the moment-of-need flow that affects conversion, and needs failure handling (mandate declined → no loan).
5. **Disbursal to the biller.** The lender pays the biller directly. DLD 2025 generally requires disbursal into the borrower's own account; direct-to-beneficiary flows need a specific exception. Verify which exception applies, and state it in the KFS; this is a compliance point to confirm, not a confirmed breach.
6. **The penal charge is ₹236 per overdue instalment** after 7 days. That is fine under the penal-charges circular (a flat fee, not capitalised). The ₹800 reserve (min ₹500, 20% of balance) is still the round-3 polish item: base it on days-to-payday × daily spend.
7. Salary detection uses `payer` containing "payroll" (checkout_engine.py:95). Real salary credits come from many employer handles and NEFT narrations; this needs a classifier or an AA bank-statement feed.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 22 | XIRR, FOIR, exposure, counter-offer and dates are right; the KFS is not hash-bound. |
| Problem-statement fit | 25 | 24 | This is the clearest "right moment" product in the app. |
| Robustness and security | 15 | 11 | Auth and consent are good; the optional idempotency key, no bureau, no mandate. |
| UX and demo value | 20 | 18 | A strong 3-tile story; the mandate step is not shown. |
| Code quality and tests | 15 | 13 | Pure functions and an e2e test; no test for terms changing between evaluate and accept. |
| **Total** | **100** | **88** | Down from 91 under the real-life lens. |

## Fix list
1. Bind the checkout KFS: return `kfs_sha256` from evaluate, require it on accept, and return 409 `KFS_CHANGED` on a mismatch. Add a test.
2. Make `idempotency_key` required (the client generates it per checkout session). Add a test that two accepts without distinct keys create one loan.
3. Stub a bureau input (existing EMIs and DPD) that feeds FOIR, plus CIC reporting in the sanction record.
4. Add a UPI-Autopay mandate step (simulated) to the accept flow and the KFS (mandate max = instalment amount), handling a failed mandate.
5. Confirm and state the disbursal-to-biller basis in the KFS.
