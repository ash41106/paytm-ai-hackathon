# PulseCredit: overall judge audit, round 1

Lens: a Paytm PS3 Credit judge, focused on "credit at the right moment" and "merchant credit they would trust and keep using", with the real-life standard from qa/BRIEF.md.

Test setup: backend :8100 with `PULSE_DEMO_DATE=2026-12-19` on a fresh test DB, UI :5180, headless Chrome. All test files were deleted and only my own PIDs were stopped. pytest: 247 passed.

## Full UI flow (every persona)
| Persona | What I saw |
|---|---|
| **Ramesh** | Consent → "Eligible with partner NBFCs (indicative)", ladder, Trust Charter, 3 lender KFS buttons. KFS: ₹60,000, all-in APR 27.94%, ~91 days. Accept → sanctioned. Risk view: CLEAR, charts, audit chain verified, review queue, "AUC 0.9018 in-sample / 0.8469 holdout (synthetic)". |
| **Priya** | Consent → eligible (Hero shown as ineligible: score 668 < 720), Bridge card, ladder (paused), Trust Charter. KFS ₹65,000 at 35.98% → accept → Active-loan card appears. Risk: CLEAR, charts. |
| **Vikram** | "Not eligible: Circular-trading risk flag"; no offers, ladder or charter. Risk: **BLOCK 82/100** with the loop proof. |
| **Arjun (checkout)** | e2e 18/18 PASS: offers without a tap, NOT_NEEDED for a small bill, KFS gate, sanction, FOIR decline with a counter-offer, reset. |
| **Profit** | ₹5.19 Cr/yr base, ₹1,939 Cr disbursed, DLG deposit ₹8.89 Cr plus ₹21.08 Cr/yr top-up. |

**0 console errors across the whole run.**

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| PS fit | 25 | 23 | Both bullets are served directly: crunch-triggered Bridge, consumer checkout at the moment of need, and Flex-EDI, Trust Charter, ladder and neutral KFS for trust. |
| Innovation | 20 | 17 | Flex-EDI with carry-forward plus a Trust Charter with computed proofs, a fraud ego-graph with time-ordered loops, a forecast-sized fee-free Bridge, and a ladder that pauses instead of punishing. The individual parts are known (revenue-based financing, cash-flow scoring); the combination and the honesty are the novelty. |
| Technical depth and correctness | 20 | 17 | One source of truth across sim, KFS and offers; XIRR; backtested quantiles; hash-bound KFS; maker-checker. Training is synthetic, and some PITCH numbers are stale (below). |
| Real-world viability and compliance | 15 | 12 | DLD 2025 (KFS, cooling-off, LSP neutrality, DLG), DPDP (purpose consent, rights, erasure), and honest thin economics. The bureau, AA, PA split, mandate and OIDC are stubs (labelled). |
| Demo UX and story | 10 | 8 | Strong, but very dense. The 3-minute story needs a guided path; Ramesh shows no step-up and the ladder is paused for Priya. |
| Code / tests / docs | 10 | 8 | 247 tests, smoke and e2e; HANDOVER thorough. **PITCH and README contain stale numbers.** |
| **Total** | **100** | **85** | |

## What a judge could catch as wrong or overclaimed (fix before submission)
**PITCH.md (several stale numbers):**
1. "Healthy kirana → **score 784**". Actual: **779**.
2. "**10 liquidity-stress days avoided** and **₹2,305 lower total cost**" for Priya. The stress metric was redefined: it is now **3 vs 0**. Total cost at the priced lender (SMFG 25.78%) is Fixed ₹72,232.87 vs Flex ₹69,361.41, a saving of **₹2,871.46**, and that saving rests on the no-bank-buffer assumption. With a 1-EDI buffer, Flex costs about ₹230 more.
3. "Fraudster → fraud score **85/100, 36 loops**". Actual: **82/100, 4 distinct time-ordered loops** (the egonet v2 change). The "−113 pts" is also stale: check the current SHAP attribution.
4. "Consumer checkout → approved at about **0.3 ms**". Measured: about **1.5–2 ms** server time. Keep "< 150 ms" as the claim.
5. "Flex-EDI: 5–15% … **with a floor and cap**". The floor is now a *carry trigger*: slow days take only flex% and carry the gap forward, with no penalty. Say so; it is a selling point.
6. "**₹188 net per loan**". HANDOVER now says there is one definition, **₹167**; ₹188 is the old per-loan figure before allocated scoring.
7. "RBAC on risk endpoints". Undersells: the API now has JWT auth, object-level checks, maker-checker and DPDP rights. Update section 7.
8. Section 2 and the business model omit the **Bridge, the ladder, KFS hash binding and the review queue**, all strong judge points.
9. "Stateless FastAPI scoring": the forecast and backtest run per request. Fine at demo scale, but describe it as precomputable in a feature store.

**README.md:**
- Line 58: Vikram "**85/100, 36 loops, −113 pts**". Stale, same as PITCH.
- Line 65: "₹188 net per loan". Stale (₹167).

**HANDOVER.md:**
- Ramesh's KFS today shows **27.94% all-in, ~91 days**, while HANDOVER says 27.86% / 92 days. The numbers drift slightly even with `PULSE_DEMO_DATE`. Either regenerate the table under the pinned date, or pin the remaining clock dependency (check which component still uses wall-clock time).

**Overclaim risks in the product itself:**
- The fraud graph uses synthetic third-party legs, and real UPI visibility is on-us only. The UI banner says so; make sure the pitch does not claim off-us loop detection.
- "Flex reduces defaults" is unproven. F8 correctly gives no Flex credit in the base case, and the pitch should match.
- Training data is synthetic. The UI labels it; the pitch's "AI underwriting" should say "validated on synthetic data; live calibration plan in the model card".

## Top fixes that would raise the score
1. **Refresh PITCH and README** from the live API under `PULSE_DEMO_DATE` (ideally with a script that prints the demo numbers, so docs cannot drift). This is the cheapest and highest-value fix.
2. **A guided 3-minute demo path** (a "Demo tour" button or a numbered script in README):
   - Priya's crunch → Bridge KFS → accept;
   - Flex vs Fixed on the Risk chart;
   - Vikram BLOCK with the loop proof;
   - Arjun at checkout;
   - Profit, stated honestly.
3. **Show the ladder working** in the demo through the what-if (e.g. preset "Ramesh at ₹2.5 L/month → ₹95k").
4. Pitch the trust narrative explicitly: the Trust Charter, pause rather than punish, the neutral lender list, the hash-bound KFS, and consent the merchant controls.
5. Find and fix the remaining wall-clock dependency so the HANDOVER numbers are reproducible.
