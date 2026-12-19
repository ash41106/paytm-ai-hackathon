# Paytm PulseCredit: AI LSP Credit Engine

**Paytm Build for India AI Hackathon · PS 3 (Credit: Merchant Working Capital & Moment-of-Need Consumer Credit)**

PulseCredit underwrites Soundbox merchants from 90 days of UPI cash flow. It catches circular-trading fraud with a money-flow graph and repays loans through a revenue-linked **Flex-EDI** instead of a bouncing fixed EDI. Offers go through a neutral, **RBI Digital Lending Directions 2025**-compliant multi-lender menu with a printable Key Fact Statement. Paytm acts as the **LSP and distributor**: loans sit on the NBFC partners' books, and Paytm's only credit exposure is a capped default loss guarantee (DLG ≤ 5%).

Nothing is mocked. The FastAPI engine computes every score, chart, graph, KFS and ₹ figure live.

## Quick start

```bat
start.bat          :: Windows: creates the venv, installs deps, launches both servers
```
```bash
./start.sh         # macOS / Linux / Git Bash
```
- Frontend: http://localhost:5173
- API and Swagger docs: http://localhost:8000/docs

Manual setup:
```bash
cd backend && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # (bin/ on mac/linux)
.venv/Scripts/python -m uvicorn main:app --port 8000
cd frontend && npm install && npm run dev
python smoke_test.py   # 22 end-to-end API checks (the backend must be running)
```

## Architecture

```mermaid
flowchart LR
  subgraph FE["React + Vite + TS (5173)"]
    T1[Merchant App] --- T2[Risk & NBFC Console] --- T3[Checkout Credit] --- T4[Paytm Profit]
  end
  FE -- "/api proxy · Bearer JWT (demo login)" --> MW
  subgraph BE["FastAPI (8000)"]
    MW["Middleware: rate limit 100/min · security headers · CORS"] --> R[Routes + Pydantic v2 strict]
    R --> CG{DPDP consent gate}
    CG --> DG[data_generator<br/>90-day seeded UPI telemetry]
    DG --> FEN[feature_engine<br/>cash-flow metrics + Holt 14-day forecast]
    DG --> FG[fraud_graph<br/>NetworkX SCC + 2–4 cycles]
    FEN & FG --> SC[scorecard_ml<br/>XGBoost + TreeSHAP → 300–900 points]
    SC --> CF[counterfactual advisor]
    SC --> FX[flex_edi_engine<br/>30-day Fixed vs Flex]
    SC --> KFS[kfs_engine<br/>3 NBFC menu + RBI KFS]
    R --> CO[checkout_engine<br/>&lt;150ms affordability]
    R --> UE[unit_economics<br/>Paytm P&L]
    R --> RB[RBAC: RISK_OFFICER only] --> FG
  end
  CG & R --> DB[(SQLite<br/>consent_ledger · audit_logs<br/>SHA-256 hash chain, append-only triggers)]
```

## Demo personas (deterministic seeds)
All figures below come from `docs/demo_numbers.md` (generated from the live API by `scripts/gen_numbers.py`, as of
`PULSE_DEMO_DATE=2026-12-19`).

| Persona | Profile | Engine outcome |
|---|---|---|
| **Ramesh**, Gurugram kirana | ₹1.66L/mo GMV, 73% of sales from repeat customers, 88/90 days | Score **779** → eligible with partner NBFCs (indicative) for **₹60,000**; no crunch; ladder at Entry |
| **Priya**, Jaipur electronics | ₹2.8L/mo average, off-season now | Score **668** → ₹65K Flex-EDI: **7 fixed bounces → 0** in the last 30 days; crunch in 4 days → **₹36,000 no-fee Bridge**; ladder paused |
| **Vikram**, Noida "trader" | Collections round-tripped through 4 loops | Fraud **82/100 BLOCK**, **4 time-ordered loops** → rejected with proof |
| **Arjun**, Bengaluru salaried | ₹55k salary, ₹4,800 balance | Shortfall detected at checkout → "Pay in 3" in a few ms: ₹4,000 today + ₹8,000 credit, ₹120 fee, all-in APR 20.27% (XIRR), hash-bound KFS + UPI-Autopay mandate |

## 3-minute judge demo
Click **Demo tour** in the top bar: it switches persona and tab for you, one narrated step at a time.
1. **Priya**: cash-flow heads-up → ₹36,000 no-fee Bridge → View Bridge KFS (₹0 fee, all-in = rate, hash-bound).
2. **Priya**: Flex vs Fixed (7 bounces → 0), Trust Charter, total cost side by side.
3. **Ramesh**: Credit Limit Ladder what-if: slide sales up and watch the next rung unlock.
4. **Vikram** (Risk Officer): fraud graph BLOCK with loop proof; the review queue with maker-checker.
5. **Arjun**: moment-of-need checkout, KFS, mandate, sanction.
6. **Paytm Profit**: honest unit economics: base ≈ ₹5 Cr a year (₹167 net per loan), CFO plan ≈ break-even, levers to profit.

## Security controls that are actually enforced
| Control | Where |
|---|---|
| DPDP purpose-bound consent, SHA-256 hashed payload, expiry, revocation; underwriting returns 403 without it | `database.py`, `security.require_consent` |
| PII masking (UPI `ra***na@paytm`, PAN `AB***21F`, mobile `+91 98***43210`) and HMAC tokenisation of graph nodes | `security.py` |
| Auth: short-lived HS256 JWT (`sub`, `role`, `merchant_id`) from `/api/auth/login` (demo persona login; disabled in production); X-Role is ignored; `/api/risk/*` needs RISK_OFFICER; object-level ownership on every merchant endpoint (no IDOR); maker-checker for resets and large fraud clears | `security.current_user`, `check_owner`, `db.four_eyes` |
| DPDP: consent only by the principal (notice version, language, channel recorded); access / correction / erasure (`/api/me/*`); retention purge; PII-minimal persona directory | `main.py`, `database.py` |
| Audit anchoring: HMAC-signed chain-head checkpoints appended to a WORM-stub file; verify detects a full chain rewrite | `db.write_checkpoint`, `verify_against_checkpoint` |
| Strict Pydantic v2 (`extra="forbid"`, ranges); negative or out-of-range values return 422 | `main.py` |
| Sliding-window rate limit of 100 req/min per IP, plus nosniff / DENY / CSP headers | `security.py` middleware |
| Tamper-evident audit trail: hash chain + SQLite triggers that block UPDATE and DELETE | `database.py` (`/api/health` verifies the chain) |

## API
`GET /api/health` · `GET /api/personas` · `GET /api/consent/{id}` · `POST /api/consent/toggle` ·
`GET /api/merchant/{id}/analyze` · `POST /api/flex-edi/simulate` · `GET /api/kfs/{merchant}/{lender}` · `POST /api/kfs/accept` ·
`GET /api/checkout/preapproved` · `POST /api/checkout/evaluate` · `POST /api/checkout/accept` · `POST /api/checkout/reset` · `POST /api/economics/simulate` · `GET /api/risk/fraud-graph?merchant_id=` · `GET /api/risk/audit-logs`

> Lender names are used to illustrate a multi-lender menu. All lender terms, registration numbers and grievance contacts are **simulated**.


## UI end-to-end test (Checkout Credit)
With a backend and the Vite UI running (e.g. `cd backend && .venv/Scripts/python -m uvicorn main:app --port 8100` and `cd frontend && API_TARGET=http://localhost:8100 UI_PORT=5180 npx vite`), run:

```
PW_DIR=<dir with node_modules/playwright-core> E2E_URL=http://localhost:5180 CHROME_PATH="C:/Program Files/Google/Chrome/Application/chrome.exe" node frontend/e2e/checkout.e2e.mjs
```
It checks the consumer header, the auto offer on all bills, NOT_NEEDED, KFS gating, sanction (loan id + cooling-off), the exposure banner, the responsible-lending decline + counter-offer, reset, and 0 console errors. Exits 1 on failure.
