# Paytm PulseCredit: one-page Round-1 submission
**PS 3: Credit (Merchant Working Capital & Moment-of-Need Consumer Credit)**

**1. Problem.** India's 6 Cr+ micro-merchants are "thin-file". They have no bureau history and no audited books, so they borrow from moneylenders at 36–60%. When lenders do serve them, rigid fixed-EDI auto-debits bounce on slow days and add ₹236 dishonour charges and bureau hits, which pushes healthy-but-seasonal merchants into default. Underwriting on GMV alone also invites **circular-trading fraud**: colluding UPI handles inflate turnover to borrow.

**2. Solution.** PulseCredit is an AI underwriting and repayment layer that runs on telemetry Paytm already has, the 90-day Soundbox/UPI settlement stream:
- **Cash-flow scorecard (300–900)**: XGBoost with exact TreeSHAP point attributions, so every decision carries human-readable reason codes ("+23 pts: 88/90 Active Soundbox Days").
- **Circular-trading graph detector**: NetworkX SCC and 2–4-length cycle detection, reciprocity, round-amount and payer-concentration signals. It blocks GMV inflation with an auditable loop proof.
- **Flex-EDI**: repayment of 5–15% of each day's settlement with a floor and cap, and nothing due on a zero-sales day.
- **14-day dip forecaster** (Holt + day-of-week seasonality): it offers credit *before* the restock crunch.
- **Moment-of-need checkout credit**: "Pay in 3" decided in under 150ms from salary-inflow stability and affordability.

**3. Demo evidence (live, computed, not mocked).** Healthy kirana → score 784, ₹60K auto-approved. Seasonal electronics shop → fixed EDI bounces 7× in 30 days, Flex-EDI 0×, 10 liquidity-stress days avoided and ₹2,305 lower total cost. Fraudster → fraud score 85/100, 36 loops, -113 pts, rejected with proof. Consumer checkout → approved at about 0.3ms server latency.

**4. Why Paytm / why now.** The Soundbox base is a unique, real-time, first-party cash-flow dataset, and the settlement waterfall makes Flex-EDI collection automatic. No competitor without a Soundbox-scale merchant footprint can replicate this.

**5. Business model.** Paytm is the LSP and distributor; loans sit on NBFC books and Paytm's only credit exposure is a DLG capped at 5%. The lender pays Paytm a share of its processing fee and interest plus a collection fee, all inside the borrower's ≤ 36% all-in APR. Paytm pays the expected DLG losses (scorecard band PDs × LGD, reduced by the Flex-EDI effect) and about ₹500 per loan to serve. Base case (3M Soundbox base, 35% eligible, 12% conversion, ₹62.5K ticket; scorecard PDs calibrated ×2.5, no Flex credit): **₹188 net per loan (30 bps), ≈ ₹5 Cr a year; thin**. On a CFO plan (PD ×3, LGD 70%) it is about break-even (−₹1.2 Cr); bear −₹13.6 Cr, bull ₹27.6 Cr. The path to profit is a 3–5 point higher distribution share, a lower cost-to-serve (₹460 vs ₹500) or bigger tickets, plus proving lower losses on live vintages. Fraud prevented and Soundbox retention are upside, shown as illustrative.

**6. Compliance by design.** RBI Digital Lending Directions 2025: a neutral multi-lender menu sorted by APR, an auto-generated KFS with all-in APR, a 3-day cooling-off period, direct bank-to-bank disbursal and grievance officers. DPDP Act 2023: purpose-bound, SHA-256-hashed, revocable consent that the API enforces, plus PII masking and tokenisation.

**7. Security & trust.** RBAC on risk endpoints, strict input validation, rate limiting, security headers, and a hash-chained, append-only SQLite audit trail that logs model version, score, reason codes and the consent hash for every decision.

**8. Scale & roadmap.** Stateless FastAPI scoring at millisecond latency per merchant. Next steps: Account Aggregator (AA) and GST data fusion, bureau-file creation for new-to-credit merchants, real-time monitoring and early-warning triggers, and live NBFC integrations through co-lending APIs.
