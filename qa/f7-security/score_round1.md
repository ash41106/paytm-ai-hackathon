# F7 Security, consent and audit: tester score, round 1

Scope: security.py (masking, HMAC tokens, RBAC, the consent gate, rate limiting, headers), CORS, the database consent ledger and hash-chained audit log, and the consent, audit, risk and review endpoints.

Method: TestClient with `PULSE_DEMO_DATE=2026-12-19` on a temporary DB (deleted afterwards), plus direct SQLite tampering. pytest is green (200).

## Probes
| Probe | Result |
|---|---|
| `GET /api/personas` with no auth (default role MERCHANT) | **200, returns every persona's raw UPI handle, mobile number and Soundbox id** (only PAN is masked) |
| `POST /api/consent/toggle` with no auth | **200: anyone can grant (or revoke) DPDP consent on behalf of any merchant** |
| `GET /api/merchant/kirana_ramesh/analyze` with no auth after that | **200, raw UPI `ramesh.kirana@paytm`, raw mobile `+919876543210`**, name, full analysis (IDOR: any caller, any merchant) |
| `X-Role: risk_officer` header | **200 on /api/risk/audit-logs.** The role is trusted from the client header (carry-over), case-insensitive |
| `X-Role: ADMIN` | 400 (validated) |
| Security headers | nosniff, DENY, no-referrer, no-store and a strict CSP are present. **No HSTS.** |
| CORS from `http://evil.com` | Preflight rejected (allow-list is localhost:5173). OK |
| Rate limit | 429 after about 95 calls in the minute. It is in memory and per client IP, so behind a load balancer or NAT every user shares one bucket, and it is lost on restart or across replicas. |
| Audit UPDATE / DELETE | Blocked by triggers (append-only). A single-row edit after dropping the trigger is **detected** by `verify_chain` (broken_at_id 1). |
| Audit full rewrite | Not detectable: the chain head is not anchored externally (no WORM, no periodic signed checkpoint). Anyone with DB write access can drop the triggers and recompute every hash. |
| DPDP erasure / data-principal rights | **No endpoint** for access, correction or erasure; no retention job. Consent revoke only blocks new processing. |
| Consent artefact | Purpose-bound (`CREDIT_UW_90D`) with a TTL and a hash; a separate nudge consent (good purpose limitation). No notice version or language, no consent-manager integration, no record of the consent channel or identity. |

## Carry-overs (all still open)
1. **RBAC trusts the client `X-Role` header** (security.py:69-82, client.ts:23). There is no authentication at all; any HTTP client can become RISK_OFFICER.
2. **The reviewer identity is free text** (F4: main.py review resolve body).
3. **No second reviewer (maker-checker)** for fraud CLEAR, the KFS reset, or the sanction reset.

## Would Paytm infosec sign off? No. Blocking items:
- **No authentication or authorisation model.** There is no session or JWT, no binding between the caller and `merchant_id` (IDOR on every merchant endpoint), and consent can be granted by a third party. Under DPDP s.6 the consent must be given *by the data principal*, and under the RBI DL Directions the borrower's explicit consent must be captured verifiably. An anonymous toggle fails both.
- **PII exposure:** raw UPI and mobile go to unauthenticated callers (`/api/personas`, `analyze` for MERCHANT). Even for the merchant themself, the API should return only what the screen needs.
- **Audit integrity** depends on DB-level triggers only; there is no external anchoring or WORM copy (RBI IT outsourcing and IT governance expect tamper-evident logs with independent retention).
- **Data-principal rights** (access, correction, erasure, grievance, s.11–13) and retention or erasure after purpose (s.8(7)) are not implemented. A data-localisation statement is absent.
- **Rate limiting** is not production-grade (per-IP in memory, no per-user or per-merchant quota, no shared store).
- The demo salt default exists outside production (fails closed in prod: good); there is no secret rotation.

## What is good
Purpose-separated consents with a TTL; a consent hash on every decision; an append-only, hash-chained audit with verification visible in the UI; masked and tokenised identifiers in the risk views; strict CORS; security headers; a fraud graph that uses tokens; and the salt failing closed in production.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 17 | Chain and triggers work. RBAC and consent semantics are not enforced against identity. |
| Problem-statement fit | 25 | 18 | Trust needs verifiable consent and data protection; the concepts are present, the enforcement is not. |
| Robustness and security | 15 | 5 | No authentication, IDOR, anonymous consent, raw PII exposed, header-trusted roles. |
| UX and demo value | 20 | 16 | The consent ledger and chain-verified badge demo well; the "probe 403" button is a good touch. |
| Code quality and tests | 15 | 10 | Tests cover RBAC 403s and the chain, but not authentication, IDOR, erasure or rate limits. |
| **Total** | **100** | **66** | |

## Prioritised fix list
1. **Authentication:** add signed session tokens (e.g. JWT, HS256 with a server secret for the demo; OIDC in production) carrying `sub`, `role` and `merchant_id`. Derive the role from the token, never from `X-Role`. Merchant endpoints check `token.merchant_id == path merchant_id`. Keep a clearly labelled demo login (persona picker issues tokens) so the UI flow is unchanged.
2. **Consent:** only the data principal's own token can grant or revoke. Record the notice version, language, channel and a timestamped artefact. Add a consent-manager stub (DPDP Rules 2025).
3. **PII minimisation:** `/api/personas` returns display names and tokens only. `analyze` returns a masked UPI and mobile unless the caller is that merchant and the screen needs them.
4. **Reviewer identity and maker-checker:** the reviewer comes from the token `sub`. Fraud CLEAR above a threshold and all resets need a second, different RISK_OFFICER approval (pending → approved).
5. **Data-principal rights:** `GET /api/me/data` (export), `POST /api/me/erase` (erase personal data and keep pseudonymised audit rows under a legal-hold note), and a retention job that purges after purpose and TTL. Document data localisation (India region).
6. **Audit anchoring:** a periodic signed checkpoint of the chain head (HMAC with a KMS key), exported to a WORM store (S3 Object Lock, or a stub file), plus verification against the last checkpoint.
7. **Rate limiting:** key by authenticated subject plus IP. Note the production need for a shared store (Redis) and an API gateway. Add HSTS.
8. **Tests:** add `backend/tests/test_security.py` covering the forged X-Role ignored, IDOR blocked (403), consent only by the principal, PII masked in personas, maker-checker required, erasure, the checkpoint detecting a full rewrite, and the rate limit per subject.
