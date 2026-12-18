# F7 Security dev log

## Round 1 fixes (score_round1.md, 66/100)
1. **Authentication.** `POST /api/auth/login` (demo: persona id or `risk.officer.1/.2`, PIN 1234) returns a 30-minute HS256 JWT with `sub`, `role` (MERCHANT / CONSUMER / RISK_OFFICER), `merchant_id`, `iat`, `exp` and `iss`.
   - The token is implemented with stdlib hmac. Tampered, alg-none and expired tokens are rejected.
   - `PULSE_JWT_SECRET` is required when `PULSE_ENV=production`, otherwise the server refuses to start. Demo login is also disabled in production.
   - The X-Role header is ignored everywhere (CORS now allows `Authorization`).
2. **Ownership (IDOR).** `check_owner` runs on every merchant/consumer endpoint (analyze, simulate, KFS get/accept, forecast, consent, nudge consent, checkout). Staff may read; only the principal may accept a KFS, take checkout credit or change consent.
3. **Consent.** Only the principal's own token can grant or revoke (staff get 403). The ledger payload records `notice_version`, `notice_language`, `channel`, `actor` and a consent-manager stub, and the audit row carries them.
4. **PII minimisation.** `/api/personas` returns display fields plus an HMAC `subject_token` only; no UPI, mobile or PAN. A logged-in principal also gets its own masked handle. Staff see masked identifiers in analyze; the owner sees its own profile with DPDP corrections applied.
5. **Reviewer and maker-checker.** The reviewer is the token `sub` (the `reviewer` body field is removed). Fraud CLEAR above ₹1 lakh policy exposure, and every reset (KFS and checkout), uses `db.four_eyes`: the first officer gets PENDING_SECOND_APPROVAL; a different officer completes it. The same person gets 403, a reused approval 409, a wrong target 404. Audited with requester and approver.
6. **DPDP rights.** `GET /api/me/data` (export), `POST /api/me/correct` (name/business/city), `POST /api/me/erase` (revokes consent, deletes nudges, corrections and collections, redacts consent payloads, records the erasure; audit rows are kept pseudonymised under a legal hold; refused while a loan is active; analyze then returns 410). `POST /api/risk/retention/purge` handles TTLs, and data localisation is documented.
7. **Audit anchoring.** `POST /api/risk/audit/checkpoint` signs (rows, head hash, time) with HMAC (`PULSE_AUDIT_KEY`, required in production) and appends it to `<db>.checkpoints.jsonl` as a WORM stub. `GET /api/risk/audit/verify` returns `anchored=false` after a full, internally consistent chain rewrite (tested).
8. **Rate limit and headers.** The rate limit is keyed by token subject plus IP, and HSTS is added.
- **UI.** The client logs in per actor behind the scenes (persona, Arjun, or risk.officer.1 when the Risk Officer toggle is on), so the demo is still one click. A "Signed in:" label shows who is acting. The checkout demo reset runs officer 1 then officer 2.
- **Tests.**
  - New `backend/tests/test_security.py` has 11 tests: login/claims, tampered/alg-none/expired tokens, forged X-Role ignored, IDOR 403s, consent by principal with the notice artefact, PII-minimal personas, maker-checker (reset and large fraud clear), DPDP access/correct/erase/purge, the checkpoint detecting a full rewrite, rate limit per subject, HSTS and fail-closed secrets.
  - The conftest `AuthClient` maps old-style calls to the data principal's own token (X-Role RISK_OFFICER → a real officer token), so all earlier tests still exercise real auth. Reset tests now do maker-checker.
  - `smoke_test.py` logs in and adds anonymous-401, IDOR-403, checkpoint and anchored checks.
- **Gates:** pytest 211 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. checkout e2e FAILURES: 0 (0 console errors). Headless check of the Risk/fraud view and the merchant Bridge flow: 0 console errors.

## Round 2 fixes (score_round2.md, 87/100: items 1–3 plus the UI caveat)
1. **No constant secrets.** When `PULSE_JWT_SECRET`, `PULSE_TOKEN_SALT` or `PULSE_AUDIT_KEY` is unset in demo mode, a random 32-byte per-process secret is used (`security._ephemeral`, with a log warning). Production still fails closed.
   - Restarts: tokens become invalid, and the client drops the cached token and logs in again once on a 401. Pseudonymous `tok_` ids change, and older checkpoints no longer verify. HANDOVER documents this and says to set the env vars for a stable hosted demo.
   - Test: two subprocesses get different JWT, salt and audit keys, and the old literals are gone from the source.
2. **Login lockout.** A new `login_attempts` table. 5 failures lock the account for 15 minutes; the lock is checked before the PIN, so even the right PIN gets 423. Audit rows are coalesced: at most one LOGIN_FAILED per user per minute (with `coalesced_failures`), plus one LOGIN_LOCKED. Success resets the counter. Tested: 401×4 → 423 → 423 with the right PIN, ≤ 1 LOGIN_FAILED row, other accounts unaffected.
3. **Checkpoint stub labelled.** The file is now `<db>.checkpoints.WORM-STUB.jsonl`, each record has `storage: "WORM-STUB"`, and the endpoints return the production note (S3 Object Lock, compliance mode, separate account). The Risk audit card has an anchor bar ("Sign checkpoint" / "Verify anchor") that shows the stub label.
4. **UI caveat verified.** On a fresh DB, each persona (Ramesh, Priya, Vikram) shows the consent gate. "Grant" uses that persona's own demo login, and the analysis then loads ("Signed in: <persona>"). 0 console errors with no filter.
- **Gates:** pytest 214 passed. `npm run build` OK. smoke on :8100 FAILURES: 0. checkout e2e FAILURES: 0. Fresh-DB headless check of 3 personas plus the anchor bar: 0 console errors.
