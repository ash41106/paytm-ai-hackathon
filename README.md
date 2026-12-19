<p align="center">
  <img src="docs/banner.svg" alt="PulseCredit: credit that moves with a merchant's cash flow" width="100%">
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-19-20232A?style=for-the-badge&logo=react&logoColor=61DAFB">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white">
  <img alt="XGBoost" src="https://img.shields.io/badge/XGBoost%20%2B%20SHAP-EB5E28?style=for-the-badge">
  <br>
  <img alt="Tests" src="https://img.shields.io/badge/tests-259%20passing-2EA44F?style=flat-square">
  <img alt="Smoke + e2e" src="https://img.shields.io/badge/smoke%20%2B%20e2e-0%20failures-2EA44F?style=flat-square">
  <img alt="QA" src="https://img.shields.io/badge/independent%20QA-90%2B%20on%20every%20feature-00BAF2?style=flat-square">
  <img alt="RBI DLD 2025" src="https://img.shields.io/badge/RBI%20Digital%20Lending-2025%20aligned-002970?style=flat-square">
  <img alt="DPDP" src="https://img.shields.io/badge/DPDP%20Act-consent%20%2B%20rights-002970?style=flat-square">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-blue?style=flat-square">
</p>

<h3 align="center">Merchant credit that people trust and keep using,<br>and credit that shows up at the moment of need.</h3>

<p align="center">
  <b>Paytm Build for India Hackathon · PS 3: Credit, grow the book and the segments</b><br>
  <sub>Built on the Soundbox / UPI cash flows Paytm already sees. Every number on screen is computed live by the API.</sub>
</p>

<p align="center">
  <a href="#-the-problem">Problem</a> ·
  <a href="#-what-pulsecredit-does">Solution</a> ·
  <a href="#-meet-the-merchants">Personas</a> ·
  <a href="#-see-it-in-action">Screenshots</a> ·
  <a href="#-features--qa-scores">Features</a> ·
  <a href="#%EF%B8%8F-architecture">Architecture</a> ·
  <a href="#-run-it-in-60-seconds">Quick start</a>
</p>

<p align="center"><img src="docs/stats.svg" alt="7 to 0 EDI bounces, zero-fee Bridge, 20.27% all-in APR, fraud 82/100 blocked, 259 tests passing" width="100%"></p>

<p align="center"><img src="docs/demo-tour.gif" alt="Guided demo tour" width="88%"></p>

<br>

## 📱 A real app, with the demo kept separate

Anyone can **sign up and use PulseCredit as a merchant**: mobile + OTP, a 4-digit MPIN, shop details in four taps,
plain-language data permission, and then the limit, loan, Bridge and ladder for **their own shop**. Everything is in **Hindi or
English**, with one question per screen for first-time borrowers in tier-2/3 towns. The sample shops (Ramesh, Priya, Vikram, Arjun)
and the risk/NBFC console live behind the **Try demo** button and a "Demo mode" banner.

<table>
<tr>
<td width="50%"><b>Landing</b><br><img src="docs/screenshots/app-landing.png" alt="Landing page"></td>
<td width="50%"><b>Home: your limit, your sales</b><br><img src="docs/screenshots/app-home.png" alt="Merchant home"></td>
</tr>
<tr>
<td><b>Onboarding: tap, don't type</b><br><img src="docs/screenshots/app-onboarding.png" alt="Onboarding"></td>
<td><b>Apply: amount, lender (cheapest first), then the KFS</b><br><img src="docs/screenshots/app-apply.png" alt="Apply"></td>
</tr>
</table>

<p align="center"><img src="docs/screenshots/app-phone-hindi.png" alt="Phone, in Hindi" width="300"></p>

| Journey | What happens |
|---|---|
| **Sign up** | Mobile → 6-digit OTP (hashed, 5-min, single-use, locks after 5 wrong tries; SMS gateway stub shows the code outside production) → name + MPIN (PBKDF2, weak PINs refused) |
| **Onboard** | Shop name, type (7 icon tiles), city, sales band; optional Soundbox ID. A sandbox feed stands in for the Soundbox ledger and builds the 90-day history |
| **Consent** | What we read, why, for how long, how to withdraw. Nothing is scored until the merchant says yes |
| **Use** | Home (limit or what to improve, Bridge alert, 30-day sales) · Apply (amount slider, neutral lender list, plain "In short" box on the KFS, sign) · My loan · Grow limit · Profile (language, withdraw consent, download / delete data, log out) |
| **Come back** | Mobile + MPIN with a progressive throttle; "Forgot MPIN" resets by OTP |

## 🎯 The problem

> A kirana owner's sales swing with weekdays, festivals and the weather. A **fixed EDI bounces** on a slow day, adds a penalty, and the
> merchant stops trusting the loan. Credit offers arrive at random, not when the cash crunch is actually coming. And a lender looking
> at UPI volume alone can be fooled by **circular trading** that inflates turnover.

PS 3 asks two questions. PulseCredit answers both:

<table>
<tr>
<td width="50%" valign="top">

### ⏱️ Credit that shows up at the right moment

A backtested **14-day cash forecast** nets the merchant's committed supplier payments. When the cautious path goes negative, a
right-sized **no-fee Bridge** is offered **2 days ahead**, with separate nudge consent, quiet hours and a frequency cap.
At checkout, a consumer's shortfall is financed in milliseconds.

**Live:** Priya's crunch is 4 days out → **₹36,000 Bridge** (up to ₹58,000), fee **₹0**, all-in 25.78%,
~₹5,568 repaid from sales in the 17-day window. Arjun's ₹12,000 bill → ₹4,000 now + ₹8,000 credit at **20.27%** all-in APR (XIRR).

</td>
<td width="50%" valign="top">

### 🤝 Lending products merchants trust and keep using

**Flex-EDI** takes a % of each day's sales: ₹0 on a no-sale day, a daily cap, slow days carried forward with no penalty, and every
promise proven in a **Trust Charter**. A **Credit Limit Ladder** shows the next rung and its exact criteria, pauses (never punishes)
when sales fall, and has a what-if slider.

**Live:** Priya goes from **7 fixed-EDI bounces → 0** in 30 days. Ramesh sits at Entry ₹60,000 (his band ceiling);
Priya's ladder is **paused, progress saved**.

</td>
</tr>
</table>

<p align="center"><img src="docs/flex-vs-fixed.svg" alt="Priya: 7 bounces on fixed EDI vs 0 on Flex-EDI; total cost ₹72,233 vs ₹69,361" width="100%"></p>

## 💡 What PulseCredit does

PulseCredit is a **lending-service-provider (LSP) engine**. It works through six steps:

| | Step | How |
|:-:|---|---|
| 📊 | **Underwrite** | Scores Soundbox merchants from 90 days of UPI cash flow (XGBoost + SHAP reason codes, 300–900) |
| 🔮 | **Anticipate** | Forecasts the next 14 days and offers a no-fee Bridge *before* the cash crunch |
| 🌊 | **Repay gently** | Collects pay-as-you-earn with Flex-EDI instead of a bouncing fixed EDI |
| 🪜 | **Grow** | Shows a Credit Limit Ladder with the exact next-rung criteria |
| 🕸️ | **Protect** | Catches circular-trading rings with a time-ordered transaction graph |
| ⚖️ | **Disclose** | Routes everything through a neutral multi-lender menu with a hash-bound Key Fact Statement (also in Hindi) |

## 👥 Meet the merchants

<p align="center"><img src="docs/personas.svg" alt="Ramesh 779 to ₹60,000; Priya 668 to ₹65,000 Flex; Vikram fraud 82/100 blocked; Arjun ₹8,000 checkout credit" width="100%"></p>

## 📸 See it in action

<table>
<tr>
<td width="50%"><b>🌊 Merchant: Bridge + Flex-EDI</b> <sub>(Priya)</sub><br><img src="docs/screenshots/merchant-priya-bridge-flex.png" alt="Merchant view"></td>
<td width="50%"><b>🪜 Credit Limit Ladder what-if</b> <sub>(Ramesh)</sub><br><img src="docs/screenshots/ladder-what-if.png" alt="Ladder"></td>
</tr>
<tr>
<td><b>🕸️ Risk: fraud graph BLOCK</b> <sub>(Vikram)</sub><br><img src="docs/screenshots/risk-vikram-fraud-graph.png" alt="Fraud graph"></td>
<td><b>🛡️ Risk: review queue, SLA + maker-checker</b><br><img src="docs/screenshots/risk-review-queue.png" alt="Review queue"></td>
</tr>
<tr>
<td><b>🛒 Moment-of-need checkout</b> <sub>(Arjun)</sub><br><img src="docs/screenshots/checkout-arjun.png" alt="Checkout"></td>
<td><b>📄 Key Fact Statement in Hindi</b> <sub>(hash-bound)</sub><br><img src="docs/screenshots/kfs-hindi.png" alt="KFS"></td>
</tr>
<tr>
<td colspan="2" align="center"><b>💰 Honest unit economics</b><br><img src="docs/screenshots/paytm-profit.png" alt="Profit" width="60%"></td>
</tr>
</table>

## 🏆 Features & QA scores

Each feature went through several rounds with a strict independent tester (correctness, PS fit, robustness/security, UX, tests),
scored for **real-life readiness**, not just a working demo. The reports are in [`qa/`](qa).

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

## 🏗️ Architecture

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

## 🎬 The 3-minute demo

Click **▶ Demo tour** in the app. It switches persona, role and tab for you, with one line of narration per step.

| # | Who | What you see |
|:-:|---|---|
| 1 | **Priya** | Cash-flow heads-up → ₹36,000 no-fee Bridge → Bridge KFS (₹0 fee, all-in = rate, hash-bound) |
| 2 | **Priya** | Flex vs Fixed: 7 bounces → 0, the Trust Charter, total cost side by side |
| 3 | **Ramesh** | Credit Limit Ladder: the exact next-rung criteria; slide sales up in the what-if |
| 4 | **Vikram** <sub>Risk Officer</sub> | Fraud **82/100 BLOCK**, 4 time-ordered loops with proof; the review queue |
| 5 | **Arjun** | Moment-of-need checkout → KFS → UPI-Autopay mandate → sanction |
| 6 | **Paytm Profit** | ₹167 net per loan in the base case, a CFO plan about break-even, and the levers to profit |

## 🚀 Run it in 60 seconds

```bat
start.bat          :: Windows: creates the venv, installs dependencies, starts API (8000) and UI (5173)
```
```bash
./start.sh         # macOS / Linux / Git Bash
```

| | |
|---|---|
| 🖥️ **App** | http://localhost:5173 (sign up with any 10-digit mobile starting 6–9) · demo at `/#/demo` |
| 📚 **API docs** | http://localhost:8000/docs |
| 📅 **Reproducible numbers** | the start scripts pin `PULSE_DEMO_DATE=2026-12-19`, matching [`docs/demo_numbers.md`](docs/demo_numbers.md) |
| ✅ **Checks** | `backend/.venv/Scripts/python -m pytest backend/tests -q` (259 tests) · `python smoke_test.py` · `node frontend/e2e/checkout.e2e.mjs` · `node frontend/e2e/merchant.e2e.mjs` (full sign-up → loan journey) |

## 🔢 Numbers you can trust

Every figure in this README, the pitch and the handover comes from **[`docs/demo_numbers.md`](docs/demo_numbers.md)**, which
`scripts/gen_numbers.py` generates from the live API with a pinned as-of date.

| Ramesh | Priya | Vikram | Scorecard | Paytm net |
|:-:|:-:|:-:|:-:|:-:|
| **779** → ₹60,000 | **668** → ₹65,000 Flex | **303**, fraud 82/100 → rejected | AUC **0.90** in-sample / **0.85** holdout | **₹167**/loan · ≈ ₹5.2 Cr/yr base<br><sub>CFO plan −₹1.2 Cr · bull ₹27.6 Cr</sub> |

## 🔐 Security & compliance

<details open>
<summary><b>RBI Digital Lending Directions 2025 · DPDP Act 2023 / Rules 2025 · Security</b></summary>

<br>

- **RBI Digital Lending Directions 2025:** Paytm acts only as the LSP, with a neutral menu sorted by all-in APR and no paid ranking. The KFS shows all-in APR plus slow/expected/worst scenarios, a 3-day cooling-off, direct bank-to-bank disbursal, GRO + Ombudsman, a sanction letter, and DLG ≤ 5% disclosed.
- **DPDP Act 2023 / Rules 2025:** purpose-bound consent that only the data principal can give (notice version, language and channel recorded), a separate consent for marketing nudges, access/correction/erasure endpoints, a retention purge, and PII-minimal APIs.
- **Security:** short-lived HS256 JWTs (secrets fail closed in production; random per-process in demo), object-level ownership (no IDOR), maker-checker for resets and large fraud clears, login lockout with coalesced audit rows, a rate limit per subject + IP, HSTS/CSP, and a hash-chained append-only audit trail with HMAC-signed checkpoints.

</details>

## 🧾 Honesty notes

<details>
<summary><b>What is synthetic, simulated or stubbed (click to expand)</b></summary>

<br>

- **Synthetic data.** The four personas and the scorecard's training set are seeded and synthetic, so the AUCs are measured on synthetic data, and PDs are calibrated ×2.5 for planning until live vintages exist.
- **Simulated partners.** Lender names illustrate a multi-lender menu; all lender terms, registration numbers and contacts are simulated.
- **Stubs, labelled in the UI and API:** bureau / KYC / Account Aggregator inputs, lender BRE and APIs, e-sign and UPI-Autopay rails, the Soundbox heartbeat feed and WORM storage. The production roadmap is in [`HANDOVER.md` §8](HANDOVER.md).
- The unit economics are thin in the base case and slightly negative on a CFO plan; the levers to profit are shown, not hidden.

</details>

## 📚 Documents

| Document | What's inside |
|---|---|
| 📝 [`PITCH.md`](PITCH.md) | The one-page submission |
| 🧭 [`HANDOVER.md`](HANDOVER.md) | File map, endpoints, verified numbers and production roadmap |
| 🔢 [`docs/demo_numbers.md`](docs/demo_numbers.md) | Generated numbers |
| 🧪 [`qa/`](qa) | Independent QA reports and dev logs per feature |

---

<p align="center">
  <img src="https://img.shields.io/badge/Made%20for-Build%20for%20India-00BAF2?style=for-the-badge">
  <br><br>
  <sub><a href="LICENSE">MIT</a> © 2026 Ashpreet Singh</sub>
</p>
