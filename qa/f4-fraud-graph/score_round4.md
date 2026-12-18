# F4 Fraud graph: tester score, round 4

Test setup: backend on :8100 with a separate test DB, UI on :5180, headless Chrome; plus an in-process TestClient run with the fraud result for kirana_ramesh patched to REFER. Test DBs were deleted and only my own PIDs were stopped. pytest: **163 passed**. The Risk view (including the "Fraud review queue" panel) renders for all 3 personas with **0 console errors**. Demo outcomes are unchanged.

## Review workflow, end to end (verified)
| Step | Result |
|---|---|
| Analyze while the engine says REFER | PENDING_REVIEW; all offers ineligible; KFS 409 |
| Queue | Has `due_at` (2 working days), `age_hours`, `sla_breached` and an open count; reason codes stored (`FG01_ROUND_TRIP: …`) |
| Resolve as MERCHANT / short note / bad outcome / bad reviewer handle / unknown id | 403 / 422 / 422 / 422 / 404 |
| Resolve CLEAR (`risk.anita`) | 200; the re-analyze gives AUTO_APPROVED, offers eligible, KFS 200 |
| Resolve the same case again | 409 |
| New evidence (score 55 → 58) | Back to PENDING_REVIEW, a new OPEN case |
| DECLINE | REJECTED_FRAUD |

Round-3 items 1–4 are all closed. The PENDING_REVIEW merchant card and the GRO / Ombudsman path are present according to the dev log; I did not render a REFER persona in the UI because none of the demo personas produces one.

## Remaining issues
1. **Reviewer identity is self-asserted.** `reviewer` is a free-text body field and the role comes from the `X-Role` header. There is no authenticated principal, so anyone who sets the header can clear a case under any name. This follows from the demo's header-based RBAC (a project-wide gap), but for a fraud override it matters most.
2. **No maker-checker:** a single reviewer can CLEAR a REFER for any exposure. Production needs dual control above an amount threshold and segregation of duties (the reviewer must not be the relationship owner).
3. **Labels are captured but not yet used:** `review_outcomes` exists, but there is no report of precision on REFER, nor of the REFER rate or drift. That is roadmap work, and it is honestly stated.
4. **Off-us loops and cash legs remain invisible.** This is a stated scope limitation.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 24 | Detection and hold/release logic all verified, including re-opening on new evidence. |
| Problem-statement fit | 25 | 23 | Fair to legitimate merchants, with a real review path and merchant communication. |
| Robustness and security | 15 | 13 | Validation and state machine are sound. Reviewer identity and dual control are missing. |
| UX and demo value | 20 | 18 | Queue panel and honest governance line; 0 console errors. The REFER merchant card is not shown in the demo flow. |
| Code quality and tests | 15 | 14 | 24+ F4 tests cover the real REFER path, multi-QR merging and resolve. |
| **Total** | **100** | **92** | |

## Fix list (none blocking)
1. Bind `reviewer` to an authenticated principal (an SSO/JWT subject) instead of the request body, and record it in the audit row (main.py:428-436).
2. Maker-checker: a CLEAR on a case whose prospective limit is above a threshold (e.g. ₹1 lakh) needs a second, different reviewer.
3. Add a small "review outcomes" metric to the Risk view (REFER rate, % cleared, average time to resolve) to start the label loop.
4. Optional, for demo value: a fourth persona or a toggle that produces a REFER, so judges can see the PENDING_REVIEW card and the queue resolve live.
