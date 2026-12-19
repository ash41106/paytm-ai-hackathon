# F1 Underwriting: tester score, round 7

Test setup: TestClient with `PULSE_DEMO_DATE=2026-12-19` on a temporary DB (deleted afterwards), plus backend :8100 and UI :5180. Only my own PIDs were stopped. pytest: **233 passed**.

## Round-6 items, re-verified
| Item | Result |
|---|---|
| AUC labelling and model card | Analyze reports "synthetic data (train in-sample / 20% holdout)", holdout AUC **0.8469**. `/api/risk/model-card` returns training data, metrics, PD calibration ×2.5, intended use and not-for, limitations, fairness and the monitoring plan (RISK_OFFICER only; merchant gets 403). |
| Bureau / KYC / AA | `data_sources` lists all three as "not available in demo (stub)". The decline rules (DPD 90+, PEP/KYC) are tested. |
| Wording | "Eligible with partner NBFCs (indicative): the lender's own credit decision at KFS acceptance is final." |
| Cold start | APPROVED_STARTER for 30–89 days of history (cohort-prior limit); DECLINED_THIN_FILE under 30 days (tested). |
| Hygiene | Refund netting and outage drop in `compute_features` (tested). Demo decisions are unchanged (779 / 668 / 303). |

## Remaining
- Training is still synthetic. That is unavoidable for a hackathon, now labelled honestly everywhere, with a monitoring plan.
- Round-5 polish items (integrity step cliffs, flat volatility above 1.0) remain minor.

## Scores
| Criterion | Pts | Score |
|---|---|---|
| Correctness | 25 | 23 |
| Problem-statement fit | 25 | 23 |
| Robustness and security | 15 | 14 |
| UX and demo value | 20 | 18 |
| Code quality and tests | 15 | 14 |
| **Total** | **100** | **92** |
