# F6 Forecast and proactive offer: tester score, round 1

Scope: `feature_engine.forecast_14d` (Holt damped trend × day-of-week factor), the crunch detector, `analyze.forecast`, the MerchantView crunch alert (MerchantView.tsx:148-155), and the Risk-view forecast chart and KPI (RiskUnderwriterView.tsx:85, 150-164).

Method: I re-implemented the same forecast and ran a **rolling-origin backtest** on held-out days: 15 origins (days 48–76), each with a 14-day horizon. I compared it with a seasonal-naive baseline, checked the ±22% band coverage, and checked how often the weak-window alarm fires against what actually happened. Earlier headless runs rendered the Risk chart with 0 console errors.

## Backtest results
| Persona | WAPE Holt | WAPE seasonal-naive | ±22% band covers | "Weakest 3 days > 30% below run-rate": predicted / actual / hits (15 origins) | Live crunch |
|---|---|---|---|---|---|
| Ramesh | 0.14 | 0.15 | 82% | 1 / 7 / **0** | **Yes, ₹6,800 in 5 days** |
| Priya | **1.09** | 1.28 | **10%** | 9 / 15 / 9 | Yes, ₹31,200 in 10 days |
| Vikram | 0.74 | 0.82 | 17% | 3 / 11 / 2 | Yes, ₹35,400 in 10 days |

## Findings
1. **The crunch fires for every persona, and for Ramesh it is essentially manufactured** (feature_engine.py:128-133). Ramesh's weakest forecast 3-day window is ₹16,279 against a run-rate of ₹16,568, a shortfall of about ₹290. The ₹6,800 "gap" is almost entirely `0.5 × 0.45 × weekly outflow`, a fixed fraction of his normal supplier payments. Any merchant who pays suppliers gets a crunch alert, so the trigger is close to always on. That is a false-alarm machine: it trains merchants to ignore the nudge, which is the opposite of "the right moment".
2. **The bands are not prediction intervals** (line 121). A fixed ±22% covers only 10% of Priya's held-out days and 17% of Vikram's. Use residual-based (empirical quantile) or bootstrap intervals, and show calibrated coverage.
3. **Accuracy is weak for volatile merchants and barely beats naive.** Priya's WAPE is 1.09 (the error exceeds the volume), only slightly better than seasonal naive. No accuracy figure is shown anywhere, so the forecast's confidence is overstated in the UI.
4. **No festival or event seasonality** (day-of-week only). Indian retail (Diwali, wedding season, month-end salary days) needs a calendar regressor. Priya's "seasonal electronics" persona is exactly the case it misses. In real use the alert would fire during the pre-festival stock build-up, when the need is real, only by coincidence.
5. **The restock assumptions are hard-coded** (0.45 and 0.5) instead of learned from the merchant's actual supplier-payment cadence (which weekday, what amount). The detector should forecast outflows (supplier payments) as well as inflows, and the gap is inflow forecast minus committed outflow minus a cash buffer.
6. **The nudge copy promises a product that does not exist.** "Your pre-approved credit line covers this gap. Draw it 1 day before …" (MerchantView.tsx:155). But the product is a term loan with an upfront fee and Flex-EDI. There is no line to draw, and the CTA does not go to an amount sized to the gap: the offer card offers the full limit (₹60k for a ₹6.8k gap). Right-sizing (₹6,800 for about 15 days) would be the actual "right moment" credit.
7. **No nudge delivery, timing or consent.** The alert is shown only when the merchant opens the app. There is no push, SMS or Soundbox voice notification, no send-time logic (e.g. 2 days before the crunch, at the merchant's quiet hour), and no frequency cap or opt-out. Under DPDP 2023, promotional use of transaction data needs its own purpose. The consent here is `CREDIT_UW_90D`, which does not cover marketing nudges; TRAI DND/TCCCPR also applies to SMS or calls.
8. **There is no backtest endpoint and no tests.** `backend/tests` has no forecast or crunch tests.
9. **The "N days ahead" is computed from the window's start**, but the alert does not check that the merchant still has time to act (e.g. a crunch in 1 day is too late for disbursal plus the 3-day cooling-off).
10. The forecast is recomputed per request with a fixed α/β/φ (not fitted). That is fine at this scale, but there is no per-merchant parameter fitting or drift monitoring.

## Real-life readiness
- **Data:** this needs T+1 settlement alignment, outage days treated as missing (not as zero sales), new merchants with fewer than 90 days (cold start: use a cohort prior), and multi-QR aggregation.
- **Risk:** a lender would want the crunch-triggered offer to be a small, short, self-liquidating amount. The forecast error should feed into the size (e.g. use the P20 inflow).
- **Regulation:** pre-approved offers need the same KFS and cooling-off as any other loan (in place via F5). The marketing consent and the DND compliance are missing.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 13 | The alarm is driven by a fixed restock fraction and fires for all personas. The bands are not calibrated. The forecast barely beats naive. |
| Problem-statement fit | 25 | 17 | The concept is exactly "credit at the right moment", but the timing signal is not trustworthy, and the offer is neither sized nor timed to the gap. |
| Robustness and security | 15 | 9 | No marketing-consent purpose, no frequency cap, no cold-start handling. |
| UX and demo value | 20 | 15 | A clear chart and an alert with a date; but the alert copy names the wrong product and there is no accuracy disclosure. |
| Code quality and tests | 15 | 7 | Compact, but magic constants and no tests or backtest. |
| **Total** | **100** | **61** | |

## Prioritised fix list
1. **feature_engine.py:123-133** replace the gap formula with: forecast inflow (P20) over the next 14 days − forecast committed outflows (from the merchant's actual supplier-payment weekday and amount pattern) − a minimum cash buffer. Alert only if the cumulative balance goes negative. Add a backtest and report precision and recall on held-out windows (target: Ramesh mostly "no crunch").
2. **feature_engine.py:121** derive the bands from backtest residual quantiles (P10–P90), and show "historical accuracy: WAPE x%" on the chart.
3. Add festival/calendar effects (a Diwali and month-end regressor, or a multiplier from last year's same-period uplift). At minimum, document it as a gap and widen the intervals around festivals.
4. **MerchantView.tsx:148-155** make it a right-sized, right-timed offer: "Get ₹6,800 now, auto-repaid from your sales in ~15 days". Pre-fill the KFS with that amount, fix the "credit line" wording, and suppress the alert if the crunch is too soon to fund (less than cooling-off plus disbursal time) or the merchant already has an active sanction.
5. Nudge plumbing: a separate consent purpose (`CREDIT_OFFER_NUDGE`), the channel (app push / Soundbox voice), send time (T−2 days), a frequency cap (≤ 1 per 14 days), opt-out, and an audit row for every nudge.
6. Cold start and data hygiene: fewer than 30 days of history means no forecast (use a cohort prior); outage days are treated as missing.
7. Add `backend/tests/test_forecast.py` covering no crunch on a stable synthetic series, a crunch on an engineered dip, band coverage ≥ 70% on a synthetic series, a cold-start path, and that the nudge is suppressed with an active sanction or without the nudge consent.
