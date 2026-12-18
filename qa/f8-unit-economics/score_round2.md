# F8 Paytm unit economics: tester score, round 2

Test setup: TestClient with `PULSE_DEMO_DATE=2026-12-19` on a temporary DB (deleted afterwards). pytest: **220 passed** (6 unit-economics tests). The developer's headless run of the Profit tab reports 0 console errors; my round-1 run of the same tab was also clean.

## Round-1 items, re-verified
| Item | Status |
|---|---|
| DLG | **Closed.** `dlg_pct` 0–5 (default 3). DLG payout = min(DLG, loss) × ticket; DLG capital ₹8.89 Cr; return on it shown; copy says "off balance sheet except DLG". |
| Losses from the scorecard | **Closed in form.** Band PDs from the live `pd_at()`: 0.65 / 1.30 / 2.36 / 4.60 / 8.80% annual. The mix is labelled a hypothesis; LGD 65%; the Flex 20% haircut has its source stated. |
| Cost to serve | **Closed.** ₹500 per loan, itemised. |
| Consistency | **Closed.** Defaults come from the live book: ₹62,500, 93 days, 23.31%, fee 2.21%, all-in 31.98% ≤ 36%; Bridge fee forgone shown; "who pays" listed. |
| Sensitivity | **Closed.** Bear/base/bull, a tornado of 14 levers, and break-even. |
| Illustrative items out of net, tests | **Closed.** |

## Is a 0.343% expected loss believable?
**No, it is optimistic by roughly 3×.** Unpacking it:
- The blended annual PD is **2.56%**; scaled to a 93-day loan that is 0.66%, × LGD 65% × (1 − 20% Flex) = **0.343% per loan**. Annualised that is about **1.3% credit cost** on the book.
- For Indian unsecured MSME and merchant working-capital lending, GNPA of 3–6% (stock) typically goes with **annual credit costs of roughly 3–5% or more** of the average book, and new-to-credit, thin-file Soundbox merchants sit at the riskier end until vintages exist.
- The scorecard PDs come from a model trained on synthetic data. The approved mix (55% at 720+) is an unvalidated hypothesis. The 20% Flex reduction is inferred from *bounces*, not defaults. All three push the loss down.
- The bear case (0.65% per loan, about 2.5% annualised) is still below the industry range, so it is not a real bear case.

**What a CFO would plan for:** an annual PD of about **6–8%** (scorecard PDs × 2.5–3) and LGD 65–75%, with **no Flex credit until cohort data exists**. That gives an annualised credit cost of **4–5%**, or about **1.0–1.3% per 93-day loan**. On the model:

| PD multiplier | Annual PD | DLG payout per loan | Net per loan | Annual net |
|---|---|---|---|---|
| ×1 (base) | 2.56% | ₹214 | ₹658 | ₹19.8 Cr |
| ×2 | 5.12% | ₹433 | ₹437 | ₹12.9 Cr |
| **×3 (CFO plan)** | **7.69%** | **₹655** | **₹212** | **₹5.9 Cr** |
| ×4 | 10.25% | ₹883 | **−₹18** | −₹1.2 Cr |

Break-even is a per-loan loss of 1.384%, which the CFO plan (about 1.0–1.3%) almost reaches. **Realistically the business is roughly break-even to thinly positive in year 1.** The upside depends on proving lower losses on live vintages, not on the current assumptions. Because DLG is 3% and per-loan losses are below 3%, **Paytm bears 100% of credit losses**; the DLG never "caps" anything at these loss levels.

## Remaining issues
1. **Default losses are optimistic** (above). Set the base PD multiplier to about 2.5–3 (or calibrate the base to the industry 4–5% annual credit cost), make the bear case ×4, and credit the Flex reduction only in the bull case.
2. **DLG is applied per loan,** but RBI's 5% cap is on the portfolio (the outstanding pool). With rolling 93-day pools the pool-level cap and per-loan cap differ. Model the DLG on the annual pool (sum of losses ≤ DLG % × pool disbursed) and state the basis.
3. The headline in the UI should say "base = scorecard PDs (synthetic training), not yet validated; CFO plan = ×3". Show the CFO-plan line next to the base.
4. A test that the bear-case loss is at least the industry floor (e.g. ≥ 3% annualised).

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 20 | Structurally correct (DLG, revenue split, cost to serve, consistency). Loss calibration is optimistic; DLG is per loan rather than per pool. |
| Problem-statement fit | 25 | 21 | Honest LSP economics; "grow the book" is shown with the risk side. |
| Robustness and security | 15 | 13 | Strict inputs and caps; tests. |
| UX and demo value | 20 | 17 | Per-loan P&L, tornado, scenarios, illustrative block. The headline still rests on the optimistic base. |
| Code quality and tests | 15 | 13 | Readable; 6 tests including an independent bisection. |
| **Total** | **100** | **84** | |

## Fix list
1. Make the base PD multiplier 2.5 (labelled "scorecard PDs × 2.5 until live vintages"), the bear ×4 and the bull ×1.5 with the Flex credit. Report the annualised credit cost % next to the per-loan loss.
2. Pool-level DLG: `dlg_payout = min(dlg% × pool, Σ losses)`.
3. UI: show both the "Model (scorecard)" and "CFO plan" net figures, with the break-even PD multiplier (~×3.9).
4. Test that the bear-case annualised credit cost is ≥ 3%.
