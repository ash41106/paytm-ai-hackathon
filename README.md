<p align="center">
  <img src="docs/banner.svg" alt="PulseCredit: credit that moves with a merchant's cash flow" width="100%">
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.110%2B-009688?logo=fastapi&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-7-3178C6?logo=typescript&logoColor=white">
  <img alt="Tests" src="https://img.shields.io/badge/tests-247%20passing-2EA44F">
  <img alt="Smoke + e2e" src="https://img.shields.io/badge/smoke%20%2B%20e2e-0%20failures-2EA44F">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-blue">
</p>

<h3 align="center">Merchant credit that people trust and keep using, and credit that shows up at the moment of need, built on the Soundbox/UPI cash flows Paytm already sees.</h3>

**Paytm Build for India Hackathon · PS 3: Credit.** PulseCredit is a lending-service-provider (LSP) engine. It underwrites Soundbox
merchants from 90 days of UPI cash flow, repays loans pay-as-you-earn instead of with a bouncing fixed EDI, offers a no-fee
Bridge *before* a cash crunch, shows a credit ladder the merchant can climb, catches circular-trading rings, and routes everything
through a neutral multi-lender menu with a hash-bound Key Fact Statement. Every number on screen is computed live by the API.

<p align="center"><img src="docs/demo-tour.gif" alt="Guided demo tour" width="88%"></p>

---

## Why it matters (PS 3)

| PS 3 question | What PulseCredit does | Live evidence (as of 2026-12-19) |
|---|---|---|
| **"Credit that shows up at the right moment"** | A backtested 14-day cash forecast nets the merchant's committed supplier payments. When the cautious path goes negative, a right-sized **no-fee Bridge** is offered 2 days ahead (separate nudge consent, quiet hours, frequency cap). At checkout, a consumer's shortfall is financed in milliseconds. | Priya: crunch in 4 days → **₹36,000 Bridge** (up to ₹58,000), fee ₹0, all-in 25.78%, ~₹5,568 repaid from sales in the 17-day window. Arjun: ₹12,000 bill → ₹4,000 now + ₹8,000 credit, all-in APR **20.27%** (XIRR) |
| **"Lending products merchants would trust and keep using"** | **Flex-EDI** takes a % of each day's sales: ₹0 on a no-sale day, a daily cap, slow days carried forward with no penalty, every promise proven in a **Trust Charter**. A **Credit Limit Ladder** shows the next rung and its exact criteria, pauses (never punishes) when sales fall, and has a what-if slider. | Priya: **7 fixed-EDI bounces → 0** in 30 days, total cost **₹69,361 vs ₹72,233**, average ₹730/day vs fixed EDI ₹768. Ladder: Ramesh at Entry ₹60,000 (at his band ceiling); Priya **paused, progress saved** |

## Screenshots

| Merchant: Bridge + Flex-EDI (Priya) | Credit Limit Ladder what-if (Ramesh) |
|---|---|
| ![Merchant](docs/screenshots/merchant-priya-bridge-flex.png) | ![Ladder](docs/screenshots/ladder-what-if.png) |
| **Risk: fraud graph BLOCK (Vikram)** | **Risk: review queue with SLA + maker-checker** |
| ![Fraud graph](docs/screenshots/risk-vikram-fraud-graph.png) | ![Review queue](docs/screenshots/risk-review-queue.png) |
| **Moment-of-need checkout (Arjun)** | **Key Fact Statement in Hindi (hash-bound)** |
| ![Checkout](docs/screenshots/checkout-arjun.png) | ![KFS](docs/screenshots/kfs-hindi.png) |
| **Honest unit economics** | |
| ![Profit](docs/screenshots/paytm-profit.png) | |

## Features and independent QA scores

Each feature went through rounds of a strict tester rubric (correctness, PS fit, robustness/security, UX, tests) with a
"real-life readiness" lens. Reports are in `qa/<feature>/score_round*.md`.

| # | Feature | What it does | QA score |
|---|---|---|---|
| F1 | Cash-flow underwriting | XGBoost + TreeSHAP reason codes (300–900), holdout AUC + model card, bureau/KYC/AA plug-in stubs, starter limit for 30–89-day merchants | **92** |
| F2 | Moment-of-need checkout | Shortfall-only "Pay in N", XIRR all-in APR, FOIR incl. bureau obligations, hash-bound KFS, required idempotency key, UPI-Autopay mandate step | **94** |
| F3 | Flex-EDI vs Fixed-EDI | One `plan()` source of truth, Trust Charter with per-merchant proofs, carry-forward, 180-day max with priced conversion, collections layer (T+1, refunds, idempotent ledger, diversion alert) | **90** |
| F4 | Circular-trading fraud graph | On-us ego-net, time-ordered loops, multi-window reciprocity, CLEAR/REFER/BLOCK with reason codes, review queue with SLA and 4-eyes | **92** |
| F5 | Multi-lender menu + KFS | Neutral sort by all-in APR (≤ 36%), computed badges, hash-bound accept, one active sanction, cooling-off dates, Hindi KFS, sanction letter | **90** |
| F6 | Forecast + proactive Bridge | Committed-outflow cash model, backtested bands, festival calendar, no-fee Bridge, nudge consent/quiet hours/frequency cap, outcome tracking | **93** |
| F7 | Security & DPDP | JWT auth (roles never from headers), object-level ownership, principal-only consent, DPDP access/correction/erasure, maker-checker, lockout, HMAC audit checkpoints | **92** |
| F8 | Unit economics | LSP/distributor P&L, scorecard-derived losses ×2.5 calibration, pool-level DLG, Model vs CFO plan, tornado, break-even, levers to profit | **90** |
| F9 | Credit Limit Ladder | Score-band rungs on conservative sales, on-time vs what was due, pause-not-punish, what-if simulator | **92** |
| — | Overall product audit | Numbers from one generated source, guided demo tour | **90** |

## Architecture

```mermaid
flowchart LR
  subgraph UI["React + Vite + TypeScript"]
    M[Merchant App] --- R[Risk & NBFC Console] --- C[Checkout Credit] --- P[Paytm Profit]
    T[[Demo tour]]
  end
  UI -- "Bearer JWT (demo login) · /api" --> GW
  subgraph API["FastAPI"]
    GW["Rate limit (subject+IP) · HSTS/CSP · strict Pydantic"] --> AUTH{"Auth + ownership<br/>+ DPDP consent gate"}
    AUTH --> FE[feature_engine<br/>cash-flow features]
    AUTH --> FG[fraud_graph<br/>ego-net loops → CLEAR/REFER/BLOCK]
    FE & FG --> SC[scorecard_ml<br/>XGBoost + TreeSHAP]
    SC --> FX[flex_edi_engine<br/>plan · Trust Charter]
    FX --> CO[collections_engine<br/>T+1 · ledger · alerts]
    SC --> KFS[kfs_engine<br/>neutral menu · hash-bound KFS]
    FE --> FC[forecast_engine<br/>crunch · Bridge · nudges]
    FX & CO --> LD[ladder_engine]
    AUTH --> CK[checkout_engine<br/>shortfall credit · XIRR]
    SC --> UE[unit_economics<br/>LSP P&L · DLG]
  end
  AUTH --> DB[("SQLite: consent ledger · hash-chained audit<br/>review queue · sanctions · collections")]
  DB --> CP[("HMAC checkpoints<br/>WORM stub")]
```

## The 3-minute demo
Click **▶ Demo tour** in the app: it switches persona, role and tab for you, with one line of narration per step.
1. **Priya**: cash-flow heads-up → ₹36,000 no-fee Bridge → Bridge KFS (₹0 fee, all-in = rate, hash-bound).
2. **Priya**: Flex vs Fixed: 7 bounces → 0, the Trust Charter, total cost side by side.
3. **Ramesh**: Credit Limit Ladder: the exact next-rung criteria; slide sales up in the what-if.
4. **Vikram** (Risk Officer): fraud **82/100 BLOCK**, 4 time-ordered loops with proof; the review queue.
5. **Arjun**: moment-of-need checkout → KFS → UPI-Autopay mandate → sanction.
6. **Paytm Profit**: ₹167 net per loan in the base case, a CFO plan about break-even, and the levers to profit.

## Quick start

```bat
start.bat          :: Windows: creates the venv, installs dependencies, starts API (8000) and UI (5173)
```
```bash
./start.sh         # macOS / Linux / Git Bash
```
- UI: http://localhost:5173 · API docs: http://localhost:8000/docs
- Optional: set `PULSE_DEMO_DATE=2026-12-19` before starting to reproduce the numbers in `docs/demo_numbers.md` exactly.
- Checks: `backend/.venv/Scripts/python -m pytest backend/tests -q` (247 tests) · `python smoke_test.py` · `node frontend/e2e/checkout.e2e.mjs`

## Numbers you can trust
Every figure in this README, the pitch and the handover comes from **[`docs/demo_numbers.md`](docs/demo_numbers.md)**, which
`scripts/gen_numbers.py` generates from the live API with a pinned as-of date. Highlights: Ramesh 779 → ₹60,000;
Priya 668 → ₹65,000 Flex-EDI; Vikram 303, fraud 82/100 → rejected; scorecard AUC 0.90 in-sample / 0.85 holdout;
Paytm net ₹167 per loan, ≈ ₹5.2 Cr a year in the base case (CFO plan −₹1.2 Cr, bull ₹27.6 Cr).

## Security & compliance highlights
- **RBI Digital Lending Directions 2025:** Paytm acts only as the LSP, with a neutral menu sorted by all-in APR and no paid ranking. The KFS shows all-in APR plus slow/expected/worst scenarios, a 3-day cooling-off, direct bank-to-bank disbursal, GRO + Ombudsman, a sanction letter, and DLG ≤ 5% disclosed.
- **DPDP Act 2023 / Rules 2025:** purpose-bound consent that only the data principal can give (notice version, language and channel recorded), a separate consent for marketing nudges, access/correction/erasure endpoints, a retention purge, and PII-minimal APIs.
- **Security:** short-lived HS256 JWTs (secrets fail closed in production; random per-process in demo), object-level ownership (no IDOR), maker-checker for resets and large fraud clears, login lockout with coalesced audit rows, a rate limit per subject + IP, HSTS/CSP, and a hash-chained append-only audit trail with HMAC-signed checkpoints.

## Honesty notes
- **Synthetic data.** The four personas and the scorecard's training set are seeded and synthetic, so the AUCs are measured on synthetic data, and PDs are calibrated ×2.5 for planning until live vintages exist.
- **Simulated partners.** Lender names illustrate a multi-lender menu; all lender terms, registration numbers and contacts are simulated.
- **Stubs, labelled in the UI and API:** bureau / KYC / Account Aggregator inputs, lender BRE and APIs, e-sign and UPI-Autopay rails, the Soundbox heartbeat feed and WORM storage. The production roadmap is in [`HANDOVER.md` §8](HANDOVER.md).
- The unit economics are thin in the base case and slightly negative on a CFO plan; the levers to profit are shown, not hidden.

## Documents
- [`PITCH.md`](PITCH.md): the one-page submission
- [`HANDOVER.md`](HANDOVER.md): file map, endpoints, verified numbers and production roadmap
- [`docs/demo_numbers.md`](docs/demo_numbers.md): generated numbers
- `qa/`: independent QA reports and dev logs per feature

## License
[MIT](LICENSE) © 2026 Ashpreet Singh
