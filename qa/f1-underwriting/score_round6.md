# F1 Underwriting: tester score, round 6 (re-audit with the real-life lens)

Context: F1 scored 91 in round 5, before the "Real-world production standard" existed. Since then the code has gained authentication and IDOR checks (F7), a KFS that caps limits at the policy limit (F5), fraud REFER/BLOCK (F4) and the forecast (F6).

Method: code review of scorecard_ml.py and feature_engine.py, plus probes with `PULSE_DEMO_DATE=2026-12-19`. pytest: 223 passed.

## Still strong
- The XGBoost scorecard has monotone constraints and exact TreeSHAP reason codes that add up to the score.
- The cut-off is calibrated to a 12% PD; limits by band (rounded down, never above policy, now enforced at the offer level too: F5 round 2); APR by score; thin-file and minimum-ticket declines with a specific appeal path; counterfactual tips.
- A fraud BLOCK overrides the score, and REFER holds the decision.
- Decisions are audited with the consent hash; endpoints are authenticated and owner-checked.

## Real-life gaps (material)
1. **The model "learns" a hand-written formula.** `_synthetic()` (scorecard_ml.py:66-90) generates labels from a fixed logit over the same 9 features, so the reported **train AUC 0.90 is in-sample on synthetic data** (line 109). It says nothing about real default prediction. The UI shows "AUC 0.9018" as a model-quality claim. For real use: train on actual repayment outcomes (Paytm's merchant-loan book), validate out-of-time, and report a Gini/KS on a holdout with a PSI drift monitor. At minimum, label it "synthetic, in-sample" everywhere it is shown (Risk KPI, personas).
2. **The PDs are not real-world calibrated.** F8 already has to multiply them by 2.5 to reach a believable credit cost. The policy table's "PD at band floor" (1%–12%) should carry the same caveat, or apply the same calibration factor.
3. **No bureau, KYC/AML or Account Aggregator inputs.** A regulated lender would not lend unsecured to an MSME using only Soundbox UPI data. A CIBIL/commercial bureau pull (existing EMIs, DPDs), PAN–GST match, and sanctions/PEP screening are mandatory steps. The design should show where these plug in (inputs to the lender's decision), even as stubs. The off-Paytm sales and liabilities blind spot also inflates or deflates both limits and FOIR.
4. **Who decides?** Under DLD 2025 the credit decision is the RE's (the NBFC's). The UI headline "Pre-approved · 1-tap disbursal" is presented as Paytm's approval. Word it as "eligible with partner NBFCs (indicative)", with the final decision taken by the lender's BRE at KFS acceptance.
5. **New merchants and data quality.** The thin-file decline is good. Merchants with fewer than 90 days of history are declined rather than scored with a cohort prior, which limits "grow the segment". Outage days and refunds are handled in F3/F6 hygiene but not in `compute_features` (the underwriting features use raw daily settlements).
6. **Model governance:** there is no model card, no challenger, no fairness check (e.g. approval rates by city tier or category), and no monitoring. Round-5 open items (step cliffs after the integrity dead zones, no volatility penalty above 1.0) are also still listed as open.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 21 | Internally consistent and explainable; the "AUC 0.90" and PD claims are synthetic and in-sample. |
| Problem-statement fit | 25 | 21 | UPI-cash-flow underwriting is the right idea for the segment; thin files are excluded rather than grown. |
| Robustness and security | 15 | 12 | Auth, consent and audit are good now; no bureau, KYC or AML stubs. |
| UX and demo value | 20 | 18 | Excellent explainability; the approval wording overstates the LSP's role. |
| Code quality and tests | 15 | 13 | Well tested; no validation harness or model card. |
| **Total** | **100** | **85** | Down from 91 under the real-life lens. |

## Fix list
1. Label the AUC as "synthetic data, in-sample". Add a holdout AUC and a model card (`/api/risk/model-card`: training data, limitations, intended use, monitoring plan).
2. Add stubbed inputs for a bureau pull (existing EMIs and DPD flags) and for KYC/PEP, with rules (e.g. DPD 90+ in 12 months gives a decline), and show them in the reason codes as "not available in demo".
3. Change the merchant copy to "Eligible with partner NBFCs (indicative)"; the final approval comes from the lender at KFS acceptance.
4. Cold-start path: 30–89 days of history gives a smaller starter limit with a cohort prior instead of a decline.
5. Feature hygiene: drop outage days and net refunds in `compute_features`, the same as the F3 replay.
