# PulseCredit: overall judge audit, round 2

Test setup: backend :8100 with `PULSE_DEMO_DATE=2026-12-19` on a fresh test DB, UI :5180, headless Chrome. All test files were deleted and only my own PIDs were stopped. pytest: 247 passed.

## Checks
| Check | Result |
|---|---|
| `docs/demo_numbers.md` vs the live app | I re-ran a copy of `scripts/gen_numbers.py` against my own backend, writing to the scratchpad (not to docs). **Identical** apart from latency (ms) lines. |
| Round-1 stale claims | All fixed in PITCH, README and HANDOVER: 779, 82/100 with 4 loops, "a few ms (< 150 ms)", carry trigger instead of floor, ₹167, the trust story, security described. No stale figures found (grep for 784 / 85/100 / 36 loops / 0.3 ms / ₹188 / floor and cap: none). |
| Clock drift | Fixed: DB timestamps and quiet hours now use the pinned date; the generated file records the as-of date. |
| **Demo tour** | 6/6 steps; each switches persona, role and tab, and the evidence element is present and visible (proactive offer, cost comparison, ladder what-if, fraud reasons, checkout, economics views). **0 console errors.** |

## Remaining honesty nits (a sharp judge could catch these)
1. **"Flex costs less in total"** (PITCH §2: "₹69,361 vs ₹72,233"; tour step 2). The saving comes entirely from expected bounce charges under the **no-bank-buffer assumption**. With a 1-EDI buffer, Fixed has 0 bounces and Flex costs about ₹230 more (shown in the app's sensitivity row). Add "(assuming no bank buffer behind the EDI)" to PITCH and the tour line, or lead with the liquidity benefit (0 bounces, a ₹730/day average below the ₹768 EDI) rather than the total.
2. **Tour step 4: "round-trips money with 5 handles".** The engine reports 4 loops involving 4 counterparty handles. Use the API figure.
3. **Tour step 5: "only the shortfall is financed".** Arjun is ₹7,200 short, but ₹8,000 is financed because ₹800 is kept as a reserve. Say "the shortfall plus a small reserve".
4. The ladder and Bridge demos are honest, but Priya's ladder is paused, so the step-up is shown only through the what-if (labelled illustrative). That is fine.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| PS fit | 25 | 24 | Both bullets are evidenced in a guided path. |
| Innovation | 20 | 17 | A strong combination (Flex + Trust Charter, the Bridge, a ladder that pauses, an ego-graph fraud detector, a hash-bound KFS); the components are known ideas. |
| Technical depth and correctness | 20 | 18 | Reproducible numbers from one source; deep tests. Synthetic training data. |
| Real-world viability and compliance | 15 | 13 | DLD, DPDP and DLG are handled; honest economics; integrations are labelled stubs. |
| Demo UX and story | 10 | 9 | The guided tour makes the 3-minute story clear. |
| Code / tests / docs | 10 | 9 | Generated numbers file, 247 tests, e2e, thorough HANDOVER. |
| **Total** | **100** | **90** | |

## Fix list (small)
1. Qualify the total-cost claim (no-bank-buffer assumption) in PITCH §2 and tour step 2.
2. Tour step 4: "4 handles / 4 loops", taken from the API.
3. Tour step 5: "the shortfall plus a ₹800 reserve".
