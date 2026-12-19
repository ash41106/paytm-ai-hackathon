# Paytm PulseCredit: one-page Round-1 submission
**PS 3: Credit. Merchant working capital that merchants trust and keep using, and credit at the moment of need.**
*Every number below comes from `docs/demo_numbers.md`, generated from the live API (as of 2026-12-19). Training data is synthetic; lender terms are simulated and labelled.*

**1. Problem.** India's micro-merchants are thin-file. When they do get credit, a rigid fixed EDI bounces on slow days: ₹236 dishonour charges, bureau hits and a growing distrust of lenders. GMV-based underwriting also invites circular-trading rings that inflate turnover. And consumers hit a shortfall exactly at the bill counter.

**2. The trust story: what a merchant actually experiences.**
- **Pay-as-you-earn Flex-EDI with a Trust Charter**, each promise checked against the merchant's own schedule: ₹0 on a no-sale day, a daily cap, never more than a fixed share of a day's sales, and no bounce or penal charges. On a slow day only the flex share is taken and the gap is carried forward with no penalty. Priya (seasonal electronics): **7 fixed-EDI bounces → 0 on Flex** in the last 30 days, **₹69,361 vs ₹72,233** total cost (the gap is the bounce charges a fixed EDI would incur; if she keeps one EDI in the bank as a buffer, Flex costs about ₹230 more, and the real win is zero bounces), and her average deduction (₹730/day) stays below the fixed EDI (₹768).
- **Credit at the right moment.** A backtested cash forecast nets committed supplier payments. Priya's crunch is forecast in 4 days, so she gets a **₹36,000 no-fee Bridge** (up to ₹58,000 if sales stay slow). The KFS states honestly that about ₹5,568 is repaid from sales in the window, the rest continues on Flex, and early repayment is free. The nudge needs a separate consent and respects quiet hours and a frequency cap.
- **A ladder merchants can see.** The Credit Limit Ladder shows the next rung, its exact criteria and progress. It pauses (progress saved) when sales fall and never downgrades on low sales. A what-if slider shows what unlocks it.
- **Consumer moment of need.** Arjun's ₹12,000 electricity bill: ₹4,000 from his balance, ₹8,000 credit paid straight to the biller, ₹120 fee, all-in APR 20.27% (XIRR), decided in a few ms (claim: < 150 ms).

**3. Why lenders and Paytm can trust it.**
- **Explainable cash-flow scorecard** (XGBoost + TreeSHAP reason codes). AUC 0.90 in-sample, 0.85 holdout, on synthetic data. Model card published; PDs ×2.5 for planning until live vintages exist.
- **Fraud graph:** Vikram is blocked at 82/100 with 4 time-ordered loops (39% round-tripped within 3 days). Refunds and two-way trade are not loops. Grey cases go to a **review queue** with an SLA and maker-checker; nobody is auto-rejected on one signal.
- **Hash-bound KFS:** accepting is bound to the exact KFS shown (sha256), with a 3-day cooling-off, one active sanction per merchant and a neutral menu sorted by all-in APR (≤ 36%, the lender prices its own rate down if needed).
- **Security:** signed short-lived JWTs (roles are never taken from headers), object-level ownership, principal-only DPDP consent with a notice artefact, access/correction/erasure, maker-checker for resets and large fraud clears, login lockout, and HMAC-signed audit checkpoints (WORM stub).

**4. Business model (honest).** Paytm is the LSP and distributor; loans sit on NBFC books, and Paytm's credit exposure is a DLG of at most 5%. The lender pays Paytm a fee share, an interest share and a collection fee, all inside the borrower's ≤ 36% all-in APR. Base case (PDs ×2.5, ₹500 cost to serve): **₹167 net per loan, ≈ ₹5.2 Cr a year**. Scorecard model ₹18.1 Cr; CFO plan (PD ×3) about break-even (−₹1.2 Cr); bear −₹13.6 Cr, bull ₹27.6 Cr. The levers to profit are a ~3-point higher distribution share, cost to serve ₹500 → ₹460, or bigger tickets, plus proving losses on live vintages. Fraud prevented and retention are shown separately as illustrative.

**5. Compliance by design.** RBI Digital Lending Directions 2025 (LSP role, neutral menu, KFS with all-in APR and scenarios, cooling-off, direct disbursal, GRO and Ombudsman, DLG cap). DPDP Act 2023 and Rules 2025 (purpose-bound consent, separate nudge consent, rights endpoints, retention purge, India data localisation).

**6. What is stubbed (stated, not hidden).** Bureau/KYC/AA inputs, lender BRE and APIs, the e-sign/mandate rails, the Soundbox heartbeat feed and WORM storage are plug-in stubs with production notes in HANDOVER §8.
