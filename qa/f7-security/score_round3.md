# F7 Security, consent and audit: tester score, round 3

Test setup: TestClient with `PULSE_DEMO_DATE=2026-12-19` on a temporary DB, with no secret env vars set; plus backend :8100 and UI :5180 in headless Chrome on a fresh DB. All test DBs were deleted and only my own PIDs were stopped. pytest: **214 passed**.

UI: each persona shows the consent gate, "Grant" logs in as that persona, the analysis loads, and the Risk view (including the chart) renders for all 3 personas. **0 console errors.**

## Attacks re-run
| Attack | Round 2 | Round 3 |
|---|---|---|
| Token signed with the old demo literal | 200 as RISK_OFFICER | **401** (the literal is gone from the source; the per-process random key is 32 bytes) |
| Token signed with the empty key / "secret" | — | 401 / 401 |
| PIN brute force on risk.officer.1 | unlimited until the IP rate limit | **401 ×4 → 423 locked**; the right PIN while locked also returns 423 |
| Audit flooding | 90 LOGIN_FAILED rows | **1 LOGIN_FAILED + 1 LOGIN_LOCKED per account** |
| alg none / tampered / expired / IDOR / consent by others / self-approval | 401 / 401 / 401 / 403 / 403 / 403 | unchanged, still blocked (round-2 probes re-run in pytest and the smoke test) |

## Remaining issues
1. **Account-lockout denial of service.** Usernames are known and the lock is per account, so an anonymous attacker can lock *both* risk officers with 5 bad PINs each and repeat every 15 minutes. That disables every maker-checker action. Standard mitigations: lock per (username, IP) or per device, use progressive delays instead of a hard lock, and let an authenticated admin or a second channel unlock. In production, login moves to OIDC or the Paytm session, where this is handled by the identity provider. It is acceptable for the demo, but it should be noted in HANDOVER.
2. Restarting invalidates tokens, `tok_` ids and old checkpoints when the env vars are not set. This is documented, and the client re-logs-in; fine for the demo.
3. The production integrations remain stubs, which is documented: OIDC, the external WORM sink, the Redis rate limiter and a consent manager.

## Real-life readiness
Infosec would accept this as a demo build with a clear production checklist: authenticated principal, object-level authorisation, consent by the data principal with a notice artefact, maker-checker, DPDP rights, an anchored and append-only audit, fail-closed secrets, no constant keys, and lockout with coalesced audit. The lockout-DoS trade-off and the stub integrations are the only notable gaps.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 24 | Every attack I tried is blocked. |
| Problem-statement fit | 25 | 23 | Verifiable consent and DPDP rights directly support merchant trust. |
| Robustness and security | 15 | 13 | Lockout can be abused for DoS; production integrations are stubs. |
| UX and demo value | 20 | 18 | Fresh-DB flow works per persona; the anchor bar is visible. |
| Code quality and tests | 15 | 14 | Security tests include separate processes for the secrets check and the lockout. |
| **Total** | **100** | **92** | |

## Fix list (polish)
1. Lockout keyed by (username, client IP), or progressive delays (1 s, 2 s, 4 s …) instead of a hard 15-minute lock for staff accounts, plus a test that an attacker from one IP cannot lock an officer logging in from another.
2. HANDOVER production checklist: OIDC, WORM sink, Redis rate limiting, consent manager, and stable secrets for hosted demos (partly present already).
