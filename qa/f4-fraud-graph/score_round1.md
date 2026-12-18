# F4 Fraud graph: tester score, round 1

Scope: backend/fraud_graph.py (96 lines), `GET /api/risk/fraud-graph`, the fraud summary inside `/api/merchant/{id}/analyze`, FraudGraphCanvas.tsx and the fraud panel in the Risk view.

Method: I ran the engine directly on the 3 personas plus adversarial and legitimate variants (by swapping in different transaction data), tested the endpoint with TestClient on a temporary DB (deleted afterwards), and reused the round-1/2/3 headless runs. The Risk view, with the graph, rendered for all 3 personas with 0 console errors.

## Results
| Case | Score | Flag | Notes |
|---|---|---|---|
| Ramesh | 0.0 | no | |
| Priya | 0.5 | no | |
| Vikram (ring) | 85.0 | **yes** | Says "36 closed loops across 5 handles"; reciprocity 58%, ₹5.65 lakh returned |
| Vikram with every amount +₹7 (evades the round-amount signal) | 75.0 | yes | Robust here because reciprocity dominates |
| Ramesh + ₹250 refunds to 30 customers (legitimate) | 34.3 | no | But it reports **"30 closed money loops"** and "14% of GMV comes from handles the merchant pays back". A refund is labelled a loop. |
| Ramesh + one trade partner who buys and sells (₹5k in, ₹6k out ×20, legitimate wholesale) | 41.9 | no | Reported as a "closed money loop", 17% reciprocity. A few more round tickets would cross 60, which means **BLOCK**. |
| 200k txns over 20k handles | — | — | **74.7 s** for one call; 60 cycles that do not involve the merchant still feed `loop_nodes`, so innocent third parties get the "colluder" label. |

Endpoint: MERCHANT gets 403 (RBAC), RISK_OFFICER without consent gets 403, an unknown merchant gets 422. Labels are masked and ids are HMAC tokens. The merchant's own analyze response removes `graph`. Good.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 16 | Works on the personas. Refunds and two-way trade count as "loops" (the `kind` column is ignored). The cycle count is inflated because each rotation or permutation of a 2–4 cycle is counted. Cycles that do not pass through the merchant are counted (lines 40-47). `loop_volume /2` is arbitrary (line 47). The round-amount test uses float `% 1000` (line 34). |
| Problem-statement fit | 25 | 19 | Protecting the book from circular-trading inflated GMV is directly relevant, and the loop proof is a strong explainable artefact. A hand-weighted score with an auto-BLOCK is not how a lender would deploy this. |
| Robustness and security | 15 | 10 | RBAC, consent, masking and tokens are good. The default HMAC salt is in code (security.py:16). Unbounded `simple_cycles` on the full graph risks a DoS on real data (75 s at 200k txns). `lru_cache` keyed by persona would serve stale data in production. |
| UX and demo value | 20 | 17 | The graph is clear, the loop proof is persuasive, and the legend and evidence are good. But "colluder" is an accusatory label for unproven third parties, and the "36 loops" figure overstates the evidence. |
| Code quality and tests | 15 | 9 | The code is compact and readable. Only 3 indirect tests (test_underwriting.py:152, 280, 330). There is no test_fraud_graph.py: no false-positive cases (refunds, a supplier who also buys), no cycle-count correctness test, no performance test, and no endpoint RBAC/consent tests specific to F4. |
| **Total** | **100** | **71** | |

## Real-life readiness (would a Paytm risk team trust this on real UPI data?)
- **Data visibility:** on real UPI, Paytm sees only the legs that pass through Paytm handles (on-us) plus the merchant's own legs. Loops of length 3 or 4 through other PSPs (@oksbi, @ybl) are invisible. The synthetic data contains third-party edges that a real PSP would not have. This must be stated, and the detection should lean on on-us data plus NPCI/bureau signals.
- **False positives:**
  - Refunds and reversals, wholesale or kirana trade partners, family members and staff-salary round trips all look like reciprocity.
  - Round amounts are normal for recharges, rent and wholesale.
  - Small merchants in a mandi or wholesale market will be flagged.
  - An automatic BLOCK on a 60 threshold with no case-review queue clashes with the Fair Practices Code (a specific reason and recourse are required) and creates reputational risk.
  - Needed: a review queue, a reason-code appeal, and a precision/recall figure on labelled data.
- **Adversarial evasion:** jittered amounts are already mostly handled. Still not handled: longer chains (> 4 hops, `length_bound=4`), time-spread loops (no time window, so a loop with a 6-month lag counts the same as a same-day loop), loops through cash or bank accounts, and many-to-many smurfing. There is no velocity or time-ordering constraint (a real loop is money returning *after* it was paid).
- **Scale:** a full rebuild per request, `simple_cycles` on everything, and an `lru_cache` of 8. Production needs an incremental graph store (or a streaming job), an ego-net capped at k hops and N edges, and a precomputed risk feature served from a feature store at p95 < 100 ms.
- **Governance:** the weights 0.40/0.25/0.20/0.15 and the cutoff of 60 are hand-set and uncalibrated. There is no model card, no drift monitoring, and no versioned thresholds (the audit says "fraud-graph-scc-v1.1", but the code has no version constant).
- **Privacy:** masking and HMAC are good. The salt must come from a KMS, and third-party handles (customers who are not the data principal) appear in a risk view under the merchant's consent only. DPDP purpose-limitation should be justified, or third parties shown as tokens only.

## Prioritised fix list
1. **fraud_graph.py:19-32** exclude `kind == refund/reversal` and net matched refunds. Measure reciprocity as min(in, out) per counterparty (net round-tripped value), not the whole inflow from anyone ever paid.
2. **fraud_graph.py:38-47** only count cycles that pass through the merchant (an ego-net), deduplicate rotations, and add a time-ordering window (the return leg within N days of the outgoing leg). Bound the work: cap the ego-net size and add a timeout. Remove the third-party-only cycles from `loop_nodes`.
3. **fraud_graph.py:47** compute loop volume as the min edge weight along each cycle (the flow that actually circulates), not the sum/2.
4. **fraud_graph.py:49-54 and main.py:196-199** replace the auto-BLOCK with REFER (manual review) in a 40–75 band and BLOCK only above that with multiple independent signals. Put the weights and thresholds in a versioned config, and return the reason codes for the adverse-action notice.
5. **UI (FraudGraphCanvas.tsx:20, 129 and the Risk panel)** rename "colluder" to "loop counterparty (unverified)". Show unique loops rather than permutations, and add a banner: "Graph built from on-us Paytm legs only".
6. **security.py:16** fail closed if `PULSE_TOKEN_SALT` is unset outside demo mode.
7. **Tests: add backend/tests/test_fraud_graph.py** covering refunds not being loops, a trade partner staying below the flag, the ring being flagged, +₹7 jitter still being flagged, cycles excluding third-party-only loops, a performance budget (e.g. 50k txns in < 2 s), and endpoint RBAC/consent/422.
8. **Performance:** replace the per-request rebuild with a precomputed per-merchant feature (cache invalidation on new txns), and document this in HANDOVER Production roadmap.
