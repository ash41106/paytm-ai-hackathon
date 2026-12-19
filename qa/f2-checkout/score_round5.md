# F2 Checkout credit (Arjun): tester score, round 5

Test setup: TestClient with Arjun's own token and `PULSE_DEMO_DATE=2026-12-19` on a temporary DB, plus backend :8100, UI :5180 and `frontend/e2e/checkout.e2e.mjs` in headless Chrome. The DB was deleted and only my own PIDs were stopped. pytest: **233 passed**.

## Round-4 items, re-verified (API)
| Check | Result |
|---|---|
| Accept without `kfs_sha256` / without an idempotency key | 422 / 422 |
| Wrong hash | 409 (no loan created) |
| Correct hash and key | 200, mandate `{UPI-Autopay, REGISTERED (simulated), max_debit ₹4,060, dates 2 Jan and 2 Feb}` |
| Same key replayed | `idempotent_replay: true` |
| Same hash with a new key (double loan attempt) | 409 (terms changed because of the open loan's exposure; no second loan) |
| Bureau EMIs in FOIR, mandate failure → no loan, salary fallback, disbursal-to-biller basis in the KFS | Covered by the 5 new tests and the KFS text |

## UI check of Arjun's checkout (e2e, 18/18 PASS)
- The header shows the consumer.
- All 3 bills get an offer **without a tap** (₹120 / ₹168 / ₹235.50 fee, all-in APR 20.27%), with latency shown.
- ₹1,850 gives NOT_NEEDED.
- The KFS is shown and Confirm is disabled until the box is ticked.
- Sanctioned with a loan id and the cooling-off date.
- The exposure banner appears; the second bill is declined as responsible lending, with a working counter-offer.
- Reset works.
- **0 console errors.**

## Remaining (minor)
- The bureau, mandate and salary classifier are simulated stubs, clearly labelled; production integrations are documented.
- The ₹500 or 20% liquidity reserve could still be days-to-payday based (polish).

## Scores
| Criterion | Pts | Score |
|---|---|---|
| Correctness | 25 | 24 |
| Problem-statement fit | 25 | 24 |
| Robustness and security | 15 | 14 |
| UX and demo value | 20 | 18 |
| Code quality and tests | 15 | 14 |
| **Total** | **100** | **94** |
