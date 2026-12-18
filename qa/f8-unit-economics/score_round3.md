# F8 Paytm unit economics: tester score, round 3

Test setup: TestClient with `PULSE_DEMO_DATE=2026-12-19` on a temporary DB (deleted afterwards). pytest: **223 passed**. The developer reports a clean headless run of the Profit tab (0 console errors); I did not re-run the UI this round.

## Verified
| Item | Result |
|---|---|
| PD calibration | Base ×2.5: annual PD 6.40%, per-loan loss 1.087%, **annualised credit cost 4.27%**, which is within the industry range. Bear ×4 gives 6.93%; bull ×1.5 with the Flex credit gives 2.03%. |
| Pool DLG | Pool losses ₹21.08 Cr = DLG payout ₹21.08 Cr; Paytm's share of losses 100% (3% DLG covers the whole pool loss). Correct, and now stated explicitly. |
| Views | Model (scorecard ×1) ₹18.09 Cr vs **CFO plan (×3, LGD 70%, no Flex) −₹1.17 Cr**; break-even PD multiplier ×3.09. |
| Levers to profit | Fee share 60 → 63%, cost to serve ₹500 → ₹462, etc. Each is solved alone and independently re-checked in the tests. |
| Honest headline | Base ₹5.19 Cr per year, 30 bps per loan: "thin". HANDOVER and PITCH updated. |

The economics are now presented honestly: the LSP margin is thin, Paytm bears all credit losses below the DLG cap, and profit depends on pricing levers or proven loss rates. A CFO would accept this framing.

## Remaining issues (minor)
1. **Two different "net per loan" figures.** `per_loan.net_inr` is ₹187.72 while `scenarios.base.net_per_loan_inr` is ₹167.41. The ₹20.31 difference is the scoring cost per loan (₹0.63 Cr / 3.1 lakh loans), included in one and not the other. Label them ("before / after scoring cost") or use one definition everywhere.
2. **"Return on DLG capital 58.4%"** divides net revenue by DLG capital (₹8.89 Cr), but the annual DLG *payout* (₹21.08 Cr) is larger than the capital, so the DLG must be replenished during the year. Show the "DLG top-ups per year" and the cash tied up, or drop the ratio. As it stands it overstates capital efficiency.
3. Validation on live vintages is still the key unknown; this is documented.

## Scores
| Criterion | Pts | Score | Notes |
|---|---|---|---|
| Correctness | 25 | 23 | Calibrated losses, pool DLG, independently checked break-evens. Two net-per-loan definitions. |
| Problem-statement fit | 25 | 22 | An honest "grow the book" P&L with the risk owned. |
| Robustness and security | 15 | 13 | Strict inputs and tests. |
| UX and demo value | 20 | 18 | The model vs CFO-plan views and the levers make a strong, credible pitch. |
| Code quality and tests | 15 | 14 | 9 tests with independent re-checks. |
| **Total** | **100** | **90** | |

## Fix list (polish)
1. Unify or label the net-per-loan figures (before and after scoring cost).
2. Replace "return on DLG capital" with DLG cash need: the average DLG balance plus the yearly top-ups (the payout).
