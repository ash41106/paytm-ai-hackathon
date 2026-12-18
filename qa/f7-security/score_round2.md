# F7 Security, consent and audit: tester score, round 2

Test setup: TestClient with `PULSE_DEMO_DATE=2026-12-19` on a temporary DB, plus backend :8100 and UI :5180 in headless Chrome. Test DBs and checkpoint files were deleted and only my own PIDs were stopped. pytest: **211 passed**.

UI: the "Signed in:" label shows and the Ramesh flow works, with **0 console errors**. On a fresh DB, Priya and Vikram stop at the consent gate (consent now needs the principal's own token, so I could not pre-grant it with curl). This is expected and was not tested further in the UI.

## Attack results
| Attack | Result |
|---|---|
| Anonymous analyze | 401 |
| Forged `X-Role: RISK_OFFICER`, no token | 401 (header ignored) |
| `alg: none` token | 401 |
| Valid merchant token with the role edited to RISK_OFFICER (signature kept) | 401 |
| Expired token | 401 |
| Ramesh → Priya analyze / consent / KFS accept | 403 / 403 / 403 |
| Officer grants consent for a merchant | 403 (only the principal) |
| Consumer → merchant analyze | 403 |
| Merchant → review queue / fraud graph | 403 / 403 |
| Maker-checker reset: officer 1 requests → officer 1 approves → officer 2 approves → reuse | PENDING / **403** / 200 DONE / 409 |
| **Token minted with the demo default secret from source** (`pulsecredit-demo-jwt-secret-not-for-production`, used when `PULSE_JWT_SECRET` is unset in demo mode) | **200 as RISK_OFFICER** |
| PIN brute force (150 tries on risk.officer.1) | 90 × 401, then 60 × 429 (only the per-IP rate limit). **No per-account lockout.** Each failure writes a `LOGIN_FAILED` audit row (audit-log flooding). |
| Unknown username | Rejected by the Literal validation (after the rate limit hit, 429) |

## Findings
1. **The demo signing key is public** (security.py:74-82). Production fails closed, which is good. But any demo deployment reachable from the internet (a judge link, a hosted demo) lets anyone with the repo mint RISK_OFFICER tokens. Fix: when `PULSE_JWT_SECRET` is unset in demo mode, generate a random secret at process start (`secrets.token_bytes(32)`), never a constant. The same applies to `PULSE_AUDIT_KEY` and the token salt.
2. **Login has no per-account lockout or backoff** (main.py:190-200), and the shared demo PIN is 1234. The per-IP limit is bypassable with many IPs. Add an attempt counter per username (lock for 15 min after 5 failures) and rate-limit `LOGIN_FAILED` audit writes (or aggregate them) so the audit log cannot be flooded.
3. **The audit checkpoint "WORM" is a file next to the DB** (`<db>.checkpoints.jsonl`). An attacker with DB write access usually has that file too. This is acceptable as a labelled stub; production needs an external sink (Object Lock or a separate account).
4. No token revocation or logout; the 30-minute TTL limits the exposure. In production, sessions come from the Paytm app or OIDC (stated).
5. **Good:** object-level checks everywhere I probed, consent by the principal only with a notice artefact, PII-minimal personas, 4-eyes with self-approval blocked and reuse blocked, DPDP export/correct/erase/purge (covered in test_security.py), HSTS, rate limit keyed by subject plus IP, fail-closed production secrets.

## Real-life readiness
The structure is now what infosec expects (authenticated principal, object-level authorisation, maker-checker, data-principal rights, anchored audit). The remaining items are deployment hygiene (the random demo secret, login lockout) and production integrations (OIDC/app session, external WORM, Redis rate limiting), which are documented.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 23 | Every authorisation path I tried behaved correctly. |
| Problem-statement fit | 25 | 22 | Verifiable consent by the principal and DPDP rights support "trust". |
| Robustness and security | 15 | 11 | A public demo signing key and no login lockout are exploitable in any hosted demo. |
| UX and demo value | 20 | 17 | One-click demo is preserved and the signed-in label is clear. Consent now has to be granted per persona in the UI. |
| Code quality and tests | 15 | 14 | 11 security tests; the smoke test covers 401/403 and the anchor. |
| **Total** | **100** | **87** | |

## Fix list
1. **security.py `_jwt_secret`, `_token_salt` and the audit key:** use a random per-process secret when unset in demo mode, and log a warning. Add a test that the module constant differs between two imports (or is not the literal string).
2. **Login:** per-username lockout (5 failures → 15 min), plus coalesced `LOGIN_FAILED` audit rows (≤ 1 per user per minute with a count). Add a test.
3. Document the external WORM sink and OIDC as production steps in HANDOVER (already partly done); keep the stub clearly labelled in the UI.
