# HANDOVER: Paytm PulseCredit

> Hackathon: Paytm Build for India AI Hackathon, PS 3 (Credit)
> Last updated: 2026-12-18
> Project root: `d:\Paytm hackathon\` (`backend/` and `frontend/` sit directly in the root)

---

## 0. CURRENT STATUS (read this first)

| Area | Status |
|---|---|
| Spec / requirements | ✅ Final (section 2 is kept for reference) |
| Backend (FastAPI, 11 modules) | ✅ Done and verified (27/27 API smoke checks pass; Checkout UI e2e `frontend/e2e/checkout.e2e.mjs` 18/18) |
| Frontend (React + Vite + TS, 4 tabs) | ✅ Done; `npm run build` gives 0 TS errors |
| Browser E2E (all personas and tabs) | ✅ 0 console errors; personas render correctly, including on rapid switching |
| README (Mermaid), start.bat, start.sh | ✅ Done |
| Round-1 pitch | ✅ `PITCH.md` (see the note in section 6) |

**Secrets in demo mode:** if `PULSE_JWT_SECRET`, `PULSE_AUDIT_KEY` or `PULSE_TOKEN_SALT` is unset, a RANDOM per-process secret is used (with a log warning). A backend restart therefore invalidates tokens (the UI logs in again automatically), changes pseudonymous `tok_` ids and makes older checkpoints unverifiable. Set the three env vars for a stable hosted demo.
**Pin the demo date (optional):** set env `PULSE_DEMO_DATE=2026-12-19` before starting the backend so every date and figure stays fixed (default: the system date).
**How to run:** double-click `start.bat` (Windows), or run `./start.sh`. The UI is at http://localhost:5173 and the API docs at http://localhost:8000/docs.
**How to verify:** with the backend running, `backend\.venv\Scripts\python smoke_test.py` should end with `FAILURES: 0`.

---

## 1. Hard rules (keep these)
1. **No static mocks.** The backend computes every number. The frontend contains only the checkout bill presets and the economics slider defaults.
2. **Deterministic data**: fixed seeds (`101/202/303/404`). Changing a generator changes the demo numbers, so re-check the targets in section 4.
3. **Paytm is only an LSP.** NBFC partners lend. The lender terms are simulated and labelled as such.
4. **Security is enforced in code** (JWT auth with object-level ownership, principal-only consent, maker-checker, masking, validation, rate limit per subject+IP, hash-chained audit with signed checkpoints, DPDP rights).
5. If the xgboost wheel fails, sklearn GBC with occlusion attribution takes over automatically (`scorecard_ml.HAVE_XGB`).

---

## 2. What was built (file map)

### Backend `backend/`
| File | What it does |
|---|---|
| `main.py` | FastAPI app: routes, strict Pydantic v2 models (`extra=forbid`), CORS, middleware, lifespan (DB init + model training + cache warm-up) |
| `data_generator.py` | Seeded 90-day UPI telemetry for 4 personas. `daily_settlements()` gives a 90-point series |
| `feature_engine.py` | 12 cash-flow features |
| `forecast_engine.py` | Holt damped-trend × DOW forecast; rolling-origin backtest (WAPE, empirical P10/P20/P90 bands); festival calendar (own-history uplift, widened bands); crunch = cash-balance model (opening-cash proxy + P20 sales − committed recurring outflows < 0); cold start < 30 days; right-sized offer + suppression (no crunch, ineligible, active loan, < 4 days lead) + nudge plan (in-app; Hindi Soundbox voice only with separate `CREDIT_OFFER_NUDGE` consent; T−2, 10:00 IST, quiet hours 21–09, ≤ 1 per 14 days). Tests: `tests/test_forecast.py` |
| `fraud_graph.py` | Versioned `CONFIG` (fraud-graph-egonet-v2.0). On-us legs only; refunds/reversals excluded and netted; time-windowed (3-day) round-trip reciprocity; bounded ego-net (≤300 nodes, cycle count + time budget); unique time-ordered loops through the merchant only; loop volume = thinnest leg; multi-window (3/7/30 d) reciprocity; @pt* handles on-us; merchant handles/QRs merged; two-way counterparties always kept in the ego-net; CLEAR / REFER (≥2 signals, or score ≥40 with a non-concentration signal, or truncated search) / BLOCK (score ≥75 with ≥2 signals, or ≥3 signals). REFER → decision PENDING_REVIEW (no offers, KFS accept 409), audit FRAUD_REFER, one OPEN case in `review_queue` with FG reason codes and a 2-working-day SLA (`GET /api/risk/review-queue`); `POST /api/risk/review-queue/{id}/resolve` (RISK_OFFICER, CLEAR/DECLINE + note) stores the outcome in `review_outcomes` and audits `FRAUD_REVIEW_RESOLVED`. CLEAR releases the hold and DECLINE gives REJECTED_FRAUD, but only for the same model version and evidence score. The queue panel is in the Risk view and the PENDING_REVIEW card in the Merchant tab + reason codes; cache keyed on data version. Tests: `tests/test_fraud_graph.py` |
| `ladder_engine.py` | F9 Credit Limit Ladder (round 2): Entry (= policy limit) → Trusted (4 on-time weeks, active ≥ 24/30, score one band up) → Proven (8 weeks, active ≥ 26/30, two bands up, growth ≥ 0% non-seasonal only) → Anchor (12 weeks, 750+, growth ≥ 5% non-seasonal only). Rung = required band's share (≤ 38%) × min(90-day avg, 30-day run-rate), ≤ ₹5 lakh, Flex affordability, Paytm net ≥ 0 under the F8 CFO plan. On-time week = Flex collected ≥ 95% of what was DUE (F3 flex_step on that week's actual sales; Trust Charter). PAUSED (progress saved) on any crunch, run-rate > 20% below average, fraud review, or a recent deduction failure; DOWNGRADED (next draw only) only on real failures: 2+ deduction failures in 8 weeks, bureau DPD or confirmed diversion (at Entry: PAUSED). What-if: `GET /api/merchant/{id}/ladder/what-if?monthly_sales=&score=` (illustrative) Tests: `tests/test_ladder.py` |
| `bureau_stub.py` | Plug-in stubs for bureau (CIC), KYC/PEP and AA (all `available: False` in the demo, shown as 'not available in demo'); rules consume them (90+ DPD / write-off → DECLINED_BUREAU, PEP/sanctions → DECLINED_KYC; bureau EMIs feed checkout FOIR) |
| `scorecard_ml.py` | XGBoost (monotone constraints) on 6,000 synthetic MSMEs. TreeSHAP gives points: `score = 660 − (22.5/ln2)·Δlog-odds`. Also the limit/APR policy and the counterfactual advisor |
| `flex_edi_engine.py` | One `plan()` prices Flex (fixed-point tenure, 180-day max + priced fixed-EDI conversion); slow-day carry-forward; calibration (largest % with tenure ≥ 90 → avg ≤ EDI); Fixed vs Flex total cost on the same 90-day replay; 30-day back-test; Trust Charter with per-merchant proofs. Tests: `backend/tests/test_flex_edi.py` |
| `kfs_engine.py` | 3 simulated NBFCs. Neutral menu: principal = policy limit (never above it; SMFG's larger amount is only a counter-offer needing its own approval), cut-offs ≥ 600, fixed lender fee; all-in APR ≤ 36% via the lender's own rate reduction (disclosed, ≥10%), else ineligible; `max_flex_pct` per lender limits the slider (a higher % gives 409 in the KFS), sorted by all-in APR, badges computed over eligible offers. KFS v2: deterministic sha256 + kfs_id, cooling-off dates (ends today+3, first deduction today+4), recovery-agent and privacy fields, EN/हिं labels, sanction-letter stub. Tests: `tests/test_kfs.py` |
| `checkout_engine.py` | Consumer moment-of-need "Pay in N": NOT_NEEDED when the balance covers the bill; finances only the shortfall (day-0 part ≤ balance, rest auto-debited the day after salary); all-in APR = XIRR of the dated schedule incl. fee; 5 checks (salary stability, bill-pay discipline from due vs paid dates, category line, exposure cap on a ₹27.5k line, FOIR incl. existing EMIs); decline reasons + counter-offer (longer split / smaller amount) |
| `unit_economics.py` | Paytm as LSP + distributor: lender-paid fee share + interest share + collection fee, minus DLG payout (≤ 5%) and cost to serve (itemised); losses = scorecard band PDs × calibration (base ×2.5, bear ×4, bull ×1.5) × approved mix × LGD, Flex credit in bull only; pool-level DLG; Model vs CFO plan; levers to profit; bear/base/bull, tornado (±20%), break-even loss rate; fraud/retention moved to an ILLUSTRATIVE block. Tests: `tests/test_unit_economics.py` |
| `security.py` | Masking (UPI/PAN/mobile), HMAC tokenize, `require_role`, `require_consent`, rate limiter (100/min/IP), security headers |
| `database.py` | SQLite `consumer_loans` (open checkout loans; atomic re-decide + insert under BEGIN IMMEDIATE, idempotency key), `consent_ledger` (SHA-256 payload hash, expiry, revoke) and `audit_logs` (hash chain + triggers that block UPDATE/DELETE), `verify_chain()` |
| `pulsecredit.db` | Created at runtime. Delete it to reset the consent and audit state |

### Frontend `frontend/src/`
| File | What it does |
|---|---|
| `App.tsx` | Top bar (persona switcher, DPDP consent pill with revoke/grant, role toggle), tabs, consent gate, stale-response guard (`reqId`) |
| `api/client.ts`, `api/types.ts` | Typed client; demo login per actor (merchant persona, consumer, or `risk.officer.1/2`) with cached 30-min JWTs sent as `Authorization: Bearer`; `ApiError` keeps the HTTP status |
| `components/MerchantView.tsx` | KPIs, score gauge, approval/rejection card, Flex-EDI slider (live API), lender cards, counterfactuals, crunch alert |
| `components/KfsModal.tsx` | RBI KFS viewer, print (print CSS), JSON download, mandatory cooling-off checkbox, then accept |
| `components/RiskUnderwriterView.tsx` | Score attribution bar chart, fraud graph, cash-flow + forecast chart, Fixed vs Flex chart, audit/consent tables. Panels stay locked for MERCHANT, with a "probe 403" button |
| `components/FraudGraphCanvas.tsx` | Custom SVG radial graph with glowing red loop edges and hover tooltips |
| `components/CheckoutCreditView.tsx` | Phone-style checkout, 3 bills, live latency, checks, "Pay in 3" |
| `components/PaytmProfitView.tsx` | 6 sliders → KPIs, comparison bar chart, revenue build-up |
| `vite.config.ts` | Tailwind v4 plugin + `/api` proxy to :8000 |

### Root
`README.md` (architecture, demo, security table) · `start.bat` / `start.sh` · `smoke_test.py` · `PITCH.md` · `.gitignore`

---

## 3. API endpoints
| Method | Path | Notes |
|---|---|---|
| GET | `/api/health` | model version, AUC, audit-chain validity |
| GET | `/api/personas` | masked when the role is RISK_OFFICER |
| GET / POST | `/api/consent/{id}`, `/api/consent/toggle` | `{subject_id, action: grant/revoke}` |
| GET | `/api/merchant/{id}/analyze` | **consent required**. Full payload + audit log entry |
| POST | `/api/flex-edi/simulate` | `flex_pct` 5–15, otherwise 422 |
| GET / POST | `/api/kfs/{merchant}/{lender}?lang=en|hi`, `/api/kfs/accept`, `/api/kfs/reset` | accept requires `cooling_off_acknowledged=true` and the `kfs_sha256` of the KFS shown (409 KFS_CHANGED if terms changed); one ACTIVE sanction per merchant (retry returns it, `idempotent_replay`); returns the sanction letter. `reset` (RISK_OFFICER) cancels the demo sanction |
| GET | `/api/checkout/preapproved?user_id=` | consent required. Pre-approved line, free headroom, open loans, balance, latency (the UI calls it automatically) |
| POST | `/api/checkout/evaluate` | `consumer_arjun` only; consent required. `{merchant_category, checkout_amount, n_instalments 3–6}` → APPROVED / DECLINED (+reasons, counter_offer) / NOT_NEEDED |
| POST | `/api/checkout/accept` | consent required; `kfs_acknowledged=true`, **required** `idempotency_key` and `kfs_sha256` (from evaluate; mismatch → 409 KFS_CHANGED); simulated UPI-Autopay mandate step (`simulate_mandate_failure` → 409 MANDATE_FAILED, no loan); returns mandate + CIC reporting; re-decides atomically against open loans (409 with reasons/counter-offer if no longer eligible); creates the loan, audit `CHECKOUT_CREDIT_SANCTIONED` with consent hash |
| POST | `/api/checkout/reset` | demo reset of the user's checkout loans. Maker-checker: officer 1 gets `PENDING_SECOND_APPROVAL` + `approval_id`, a different officer completes it (the UI does both demo logins in one click); or the consumer itself with `PULSE_DEMO_MODE=1` and consent. Audited with requester and approver |
| POST / GET | `/api/auth/login`, `/api/auth/me` | demo login (username = persona id or `risk.officer.1`/`.2`, PIN `1234`) → HS256 JWT, 30 min; disabled when `PULSE_ENV=production`; secret `PULSE_JWT_SECRET` (required in production). Lockout: 5 wrong PINs → 423 for 15 min (checked before the PIN); LOGIN_FAILED audit rows coalesced (≤ 1/user/min) |
| GET / POST | `/api/me/data`, `/api/me/correct`, `/api/me/erase` | DPDP access / correction (name, business, city) / erasure (audit kept pseudonymised; refused with an active loan) for the caller's own data |
| POST / GET | `/api/risk/audit/checkpoint`, `/api/risk/audit/verify`, `/api/risk/retention/purge` | RISK_OFFICER: HMAC-signed chain-head checkpoint to `<db>.checkpoints.WORM-STUB.jsonl` (a labelled stub; production: S3 Object Lock in a separate account; key `PULSE_AUDIT_KEY`), verification against it, retention purge |
| POST / GET | `/api/economics/simulate`, `/api/economics/defaults` | strict ranges (DLG ≤ 5, APR ≤ 36, scenario bear/base/bull); defaults derived live from the demo book |
| GET / POST | `/api/consent/nudge/{id}`, `/api/consent/nudge` | separate marketing-nudge consent (CREDIT_OFFER_NUDGE), audited |
| GET | `/api/forecast/{id}/backtest` | RISK_OFFICER; WAPE, band quantiles, coverage |
| GET | `/api/kfs/{merchant}/{lender}?product=bridge&amount=` | Bridge KFS (no fee, window tenure, all-in APR = rate ≤ 36%); 409 if no bridge offer or another lender; accept with `product: "bridge"` |
| GET | `/api/merchant/{id}/forecast?opening_cash=` | consent; recomputes the crunch and the offer with the merchant's own balance |
| GET / POST | `/api/risk/nudges`, `/api/risk/nudges/{id}/outcome` | RISK_OFFICER; nudge outcomes (take-up, crunch happened) → take-up rate and crunch precision; KFS accept auto-marks take-up |
| POST | `/api/merchant/{id}/nudge/schedule` | RISK_OFFICER (daily offer job); applies suppression rules; idempotent per crunch window; audit `NUDGE_SCHEDULED` |
| GET | `/api/merchant/{id}/ladder`, `/api/merchant/{id}/ladder/what-if`, `/api/risk/ladder-policy` | F9 ladder for the owner/staff (rungs, next-rung criteria with progress, status, rules); policy table for RISK_OFFICER |
| POST | `/api/risk/demo/force-review` | DEMO ONLY (404 in production), RISK_OFFICER: `{merchant_id, on}` forces a fraud REFER to show the under-review card (never softens a BLOCK); audited |
| GET | `/api/risk/model-card` | RISK_OFFICER; model card (SYNTHETIC training data, train AUC 0.9018 in-sample / holdout 0.8469, PD calibration ×2.5 shared with F8, intended use, limitations, monitoring plan) |
| GET | `/api/risk/fraud-graph?merchant_id=` | **RISK_OFFICER** only |
| GET | `/api/risk/audit-logs` | **RISK_OFFICER** only |

---

## 4. Verified demo numbers (re-check these if you change the generators or the model)
| Persona | Score | Decision | Key numbers |
|---|---|---|---|
| kirana_ramesh | 779 (PD 0.6%) | AUTO_APPROVED | ₹60,000 limit (750+ band, 38% of GMV, rounded down). Priced lender **Hero FinCorp 20.84%** (all-in 27.86%; Aditya 22.84% / 32.2%, SMFG 24.34% / 34.76%). Default Flex 12.5% → expected 92 days, avg ₹686.43/day ≤ fixed EDI ₹700.92; total cost Flex ₹63,151.69 vs Fixed ₹63,623.69 (same interest; 2 expected bounces = ₹472; with a 1-EDI bank buffer Flex costs ₹68.51 more); stress days 9 vs 8; 5% → 180-day max. Forecast: **no crunch** (P20 sales cover committed Monday/Thursday restocks; backtest WAPE 12.8%), so no proactive offer. 73% of sales from repeat customers (20% of customers), 88/90 days |
| electronics_priya | 668 (PD 4.0%) | APPROVED_FLEX_EDI | ₹65,000 (640+ band, 24%). Priced lender **SMFG 25.78%** (list 28.78%, rate reduced by the lender to keep all-in ≤ 36%: 35.98%; Aditya 27.01% / 35.98%; Hero ineligible, cut-off 720); max Flex 8.5%. Default Flex 8.5% → expected 95 days, avg ₹730.12/day ≤ EDI ₹768.13; Fixed **7** bounces vs Flex **0** (last 30 d); stress days 3 vs 0; total cost Flex ₹69,361.41 vs Fixed ₹72,232.87 (Flex interest ₹275.46 less; 11 expected bounces = ₹2,596 assuming no bank buffer; with a 1-EDI buffer Flex costs ₹229.55 more); out-of-sample (calibrate on days 1–60 → 7.5%) does NOT repay on days 61–90. Forecast: **crunch in 5 days** (weekly Tuesday restock ~₹31,400 vs P20 off-season sales; WAPE 109.5%, honest wide bands) → proactive **Bridge** at SMFG (as of 2026-12-19): **₹36,000** (expected gap rounded up), up to ₹58,000 if sales stay slow; fee ₹0 (waived by lender, simulated), all-in APR 25.78% (= rate), 17-day window to 2027-01-05, ₹432.26 interest if held to the end; honestly: ~₹5,568 repaid from sales in the window, ~₹30,432 continues on Flex-EDI (~43 days in total) unless prepaid (free); ≤ 1 bridge per 90 days; nudge 2 days before at 10:00 IST. Dates and amounts move with the date: set `PULSE_DEMO_DATE=YYYY-MM-DD` to pin them |
| ladder (F9) | n/a | n/a | Ramesh: ACTIVE, Entry ₹60,000; every rung is capped at his own top band (38% × ₹1.66L), so 'no step-up yet: higher sales raise it'. Priya: **PAUSED, progress saved** (crunch forecast + 30-day sales 59% below the 90-day average; seasonal, so growth is not used). Vikram: not eligible |
| fraud_vikram | 303 (PD 96%) | REJECTED_FRAUD (graph BLOCK AND score < 600 cut-off) | fraud 82/100 (fraud-graph-egonet-v2.0, on-us legs only), 4 distinct time-ordered loops through the merchant, round-trip reciprocity 39% / 42% / 50% within 3 / 7 / 30 days, top-5 payers 58%; Ramesh 0 / Priya 0.5 CLEAR; no score tips, only the 90-day re-review path |
| consumer_arjun | n/a | APPROVED (each of the 3 bills, from a fresh line) | balance ₹4,800 (persona data), line ₹27,500, disposable ₹20,503/mo, 9/9 bills on time. Electricity ₹12,000: ₹4,000 today + 2 × ₹4,060 → ₹120 fee · all-in APR ≈19.5% (XIRR; exact value depends on today vs next salary date). Flight ₹15,500 → ₹11,200 credit, ₹168 fee; Hospital ₹20,000 → ₹15,700 credit, ₹235.50 fee. Day-0 always leaves a reserve of min(₹500, 20% of balance). Outstanding principal amortises by the dated schedule. After accepting Electricity (balance ₹800), Flight is DECLINED on FOIR (~56%) with a longer-split counter-offer; the line then blocks the Hospital bill (exposure cap). ₹1,850 bill → NOT_NEEDED. ~2–5 ms server latency (profile rebuilt per call) |
| economics (defaults, base) | n/a | n/a | LSP/distributor model; ticket ₹62,500, 93 days, APR 23.31%, fee 2.21% (demo book). PDs calibrated ×2.5 (synthetic scorecard), no Flex credit: credit cost **4.27%/yr** (1.087% per loan); net **₹188/loan (30 bps), ₹5.19 Cr/yr**; Paytm bears 100% of losses (below the 3% pool DLG). **Model (scorecard ×1): ₹18.09 Cr · CFO plan (×3, LGD 70%): −₹1.17 Cr** · bear (×4) −₹13.63 Cr (6.93%/yr) · bull (×1.5 + Flex 20%) ₹27.56 Cr. Break-even at PD ×3.09. Net per loan has ONE definition: annual net ÷ loans after pool DLG, cost to serve and allocated scoring (₹167 base). DLG cash: deposit ₹8.89 Cr + top-up ₹21.08 Cr/yr (replaces 'return on DLG capital'). Levers to CFO-plan break-even (each alone): fee share 60→63%, interest share 8→9%, collection fee 0.5→0.56%, cost-to-serve ₹500→₹462, ticket ₹62.5k→₹67.4k |

---

## 5. Task checklist
- [x] Phase 1: scaffold (venv + deps incl. xgboost; Vite React-TS + Tailwind v4 + recharts + lucide)
- [x] Phase 2: backend core (data, features, fraud graph, scorecard, Flex-EDI, KFS, economics, checkout)
- [x] Phase 3: security & data (consent ledger, hash-chained audit, RBAC, masking, rate limit, headers)
- [x] Phase 4: frontend (all 4 tabs, KFS modal, SVG fraud graph)
- [x] Phase 5: README + start scripts
- [x] Phase 6: one-page pitch (`PITCH.md`)
- [x] Phase 7: verification (smoke test 22/22; `npm run build` gives 0 TS errors; headless Chrome E2E with 0 console errors; revoke gives 403 and re-grant gives 200; MERCHANT on risk endpoints gives 403; negative input gives 422)

---

## 6. Known limitations / ideas for the next person
- **PITCH.md**: the hackathon's official "8 guidelines" were not available, so the pitch uses 8 standard sections. Re-map it to the official template.
- The bundle is about 780 KB (recharts). Code-split with `React.lazy` per tab if needed. It does not affect the demo.
- The rate limiter and caches are in-memory (single process). For production use Redis and multiple workers.
- Every `analyze` call writes an audit row (by design). Delete `backend/pulsecredit.db` to reset before a demo. Checkout loans persist: use "Reset demo" on the Checkout tab (`POST /api/checkout/reset`) between demo runs.
- Lender names are real companies used illustratively; their terms are simulated. Keep the "(simulated)" labels.
- Possible next features: Account Aggregator / GST inputs, a model monitoring page (PSI drift), multi-language merchant UI (Hindi), a consent-expiry banner.

---

## 8. Production roadmap (Flex-EDI collections: what is modelled vs still to build)
Modelled in code (`collections_engine.py`, `POST /api/flex-edi/collections/run`, RISK_OFFICER):
- Data hygiene before every replay: dedupe on UTR `txn_id` (skipped when the feed has no ids), refund/chargeback/reversal netting (a negative day carries forward), outage days dropped rather than counted as zero sales, a thin-history (< 60 days) heavier haircut.
- T+1 payout batches (Sunday/holiday sales roll into the next business-day batch); deduction per batch.
- An idempotent collection ledger: SQLite `flex_collections`, UNIQUE(merchant_id, batch_date); a retry inserts nothing.
- A backup UPI-Autopay trigger after 7 batches in a row with ₹0 collected; a sales-diversion alert (7-day sales < 50% of the prior 28-day weekly median while active ≥ 6/7 days).
- Calibration stress guard (sales −20%), an out-of-sample check (1–60 → 61–90), and a bootstrap expected loss of the 180-day residual (LGD 65% assumed).
Still roadmap (not integrated):
- An escrow/split arrangement on the lender's (RE) settlement account with Paytm PA, and a collections waterfall. Repayment must flow to the RE, never to an LSP pool.
- Real UPI-Autopay/NACH mandate registration and presentation; the PA reconciliation file (split ids, partial/failed splits, retries).
- A real Soundbox heartbeat/app-activity feed for the diversion alert (the demo treats every non-outage day as active), and new-VPA-on-device detection.
- A bank-holiday calendar, and instant-settlement batches.
- Cohort-level out-of-sample back-tests, and pricing sign-off: cost of funds, the ₹2,000 cap and the LGD are stated assumptions.
- Modelling bounces of the conversion-phase EDI.

### Fraud graph (F4): still roadmap
- A streaming/incremental graph store and a precomputed per-merchant risk feature in a feature store (p95 < 100 ms). The current in-process cache is keyed on data version only.
- Off-us loops via NPCI/bureau signals; chains longer than 4 hops; cash/bank-account loops; many-to-many smurfing.
- Use the stored review outcomes as labels: a precision/recall study, then calibrating the weights; REFER-rate drift monitoring; drift monitoring; a case-management queue UI for REFER with a reason-code appeal (Fair Practices Code).
- The HMAC salt from a KMS (the code fails closed when `PULSE_ENV=production`). Third-party handles are shown only as masked labels with tokenised ids, under the merchant's consent purpose.

### KFS / multi-lender (F5): still roadmap
- A real lender API handshake: each NBFC's BRE decides (the LSP only routes; cut-offs and APR adjustments here are simulated), then e-sign, mandate registration, disbursal, and a status machine (SANCTIONED → DISBURSED → ACTIVE → CLOSED) with reconciliation.
- A full Hindi KFS (the field labels and key clauses are translated now) and other languages; a lawyer-reviewed KFS template.
- Disbursal-date-driven cooling-off (it currently assumes same-day disbursal).

### Forecast / proactive offer (F6): still roadmap
- The real bank balance via Account Aggregator (the opening cash is a proxy now); a regional festival calendar; a cohort prior for cold start.
- A push/voice delivery service (the plan is computed and stored, not sent); a Soundbox TTS integration; opt-out handling in the channel.
- Model monitoring: WAPE drift per merchant segment. Priya's WAPE of 109% shows that single-merchant seasonal series need wider bands or a hierarchical model.

### Security (F7): still roadmap
- Replace the demo login with the Paytm app session / OIDC (staff via SSO + MFA). Keys (`PULSE_JWT_SECRET`, `PULSE_AUDIT_KEY`, `PULSE_TOKEN_SALT`) come from a KMS with rotation; token revocation list.
- Checkpoints go to real WORM storage (S3 Object Lock) on a schedule; the rate limiter moves to Redis behind an API gateway/WAF.
- A registered DPDP Consent Manager integration; a scheduled retention job; data localisation (India region) is documented, not enforced by infra here.

---

## 7. Log
| Date | Who | What was done | Blockers / notes |
|---|---|---|---|
| 2026-12-18 | Claude | Wrote the handover from the requirements prompt | none |
| 2026-12-18 | Claude | Built all phases 1–7. Calibrated the scorecard (PDO 22.5, base 660), fixed a persona race in the frontend (stale-response guard), RBAC panels locked for MERCHANT, verified via smoke test + headless E2E | none |
| 2026-12-18 | Claude (F2 dev) | F2 round 2: XIRR APR, NOT_NEEDED, shortfall-only financing, consumer_loans exposure ledger, accept + KFS sheet, pre-approved auto-offer, decline reasons + counter-offers, bill due dates; 27 tests in `backend/tests/test_checkout.py` | see `qa/f2-checkout/dev_log.md` |
| 2026-12-18 | Claude (F3 dev) | F3 round 2: one source of truth for Flex total (sim/KFS/offers), max-tenure conversion, slow-day carry-forward, cap ≥ floor 422, calibration avg ≤ EDI, same-basis days-to-repay, Trust Charter (API + Merchant tab + KFS), cost comparison; 46 tests in `test_flex_edi.py` | see `qa/f3-flex-edi/dev_log.md` |
| 2026-12-18 | Claude (F3 dev) | F3 round 3: fair stress metric, cost split + bank-buffer sensitivity, KFS scenarios/carry clause/schedule annex, stress-guard calibration, OOS + expected loss, collections layer (hygiene, T+1, idempotent ledger, backup mandate, diversion); 139 tests | see `qa/f3-flex-edi/dev_log.md` |
| 2026-12-18 | Claude (F4 dev) | F4 round 1 fixes: ego-net time-ordered loops, refund netting, round-trip reciprocity, REFER/BLOCK with reason codes, on-us scope, bounded compute (50k txns ≈0.3 s), salt fail-closed, UI relabel; 12 tests in `test_fraud_graph.py` | see `qa/f4-fraud-graph/dev_log.md` |
| 2026-12-18 | Claude (F4 dev) | F4 round 2: REFER holds the decision (PENDING_REVIEW + review queue + FRAUD_REFER audit), multi-window reciprocity, truncation → REFER, decoy-proof ego-net, @pt* handles + merchant handle merge, B2B concentration alone stays CLEAR; 20 F4 tests | see `qa/f4-fraud-graph/dev_log.md` |
| 2026-12-18 | Claude (F4 dev) | F4 round 3: review resolve endpoint + SLA + stored outcomes + Risk queue panel + merchant PENDING_REVIEW card; real-REFER and multi-QR tests | see `qa/f4-fraud-graph/dev_log.md` |
| 2026-12-18 | Claude (F5 dev) | F5 round 1: policy-capped principal, 600 floor, all-in APR cap with fee reduction, computed badges + all-in sort, hash-bound idempotent accept, cooling-off dates, Hindi labels, recovery/privacy fields, sanction letter; 13 tests in `test_kfs.py` | see `qa/f5-kfs/dev_log.md` |
| 2026-12-18 | Claude (F5 dev) | F5 round 2: fixed fees with lender rate reduction for the all-in cap, per-lender max Flex %, one lender across slider/headline/KFS (`priced_lender_id`), Active-loan card (`active_sanction`), scenarios lead with total payable + APR note, slow-period stress in the EL bootstrap | see `qa/f5-kfs/dev_log.md` |
| 2026-12-18 | Claude (F6 dev) | F6 round 1: forecast_engine (committed-outflow cash model, backtest bands, festivals, cold start), right-sized offer + suppression + nudge plan with separate consent; KFS amount pre-fill; HANDOVER section 4 refreshed for the priced lenders | see `qa/f6-forecast/dev_log.md` |
| 2026-12-18 | Claude (F6 dev) | F6 round 2: expected-gap default + slow-sales upper option, cap-compliant minimum ticket, bridge (free early repay), opening-cash disclosure + balance override endpoint, `scheduled_at` ISO, nudge outcomes (take-up, precision) | see `qa/f6-forecast/dev_log.md` |
| 2026-12-18 | Claude (F6 dev) | F6 round 3: proactive offer = no-fee Bridge (expected gap, slow-sales upper option, crunch-window tenure, all-in = rate), no principal inflation, withheld with NO_COMPLIANT_PRICING when no lender fits; Bridge KFS + accept | see `qa/f6-forecast/dev_log.md` |
| 2026-12-19 | Claude (F6 dev) | F6 round 4: gap/offer monotone in opening cash (property test), honest repayment headline (repaid in window, rolls into Flex, total days), bridge ≤ 1 per 90 days + fee-waived note, `PULSE_DEMO_DATE` pin | see `qa/f6-forecast/dev_log.md` |
| 2026-12-19 | Claude (F7 dev) | F7 round 1: JWT demo login (X-Role ignored), ownership checks, principal-only consent with notice artefact, PII-minimal personas, token reviewer + maker-checker, DPDP access/correction/erasure + retention purge, HMAC audit checkpoints, rate limit per subject+IP, HSTS; UI login per actor; `test_security.py` | see `qa/f7-security/dev_log.md` |
| 2026-12-19 | Claude (F7 dev) | F7 round 2: random per-process demo secrets (no constants), login lockout 5/15 min with coalesced audit, checkpoint WORM-STUB labelling + UI anchor bar, UI auto re-login on 401; fresh-DB headless check of all 3 personas | see `qa/f7-security/dev_log.md` |
| 2026-12-19 | Claude (F8 dev) | F8 round 1: unit economics rebuilt (LSP/distributor revenue, DLG, scorecard-derived losses, itemised cost to serve, demo-book defaults, scenarios, tornado, break-even, illustrative block); base ₹19.77 Cr/yr | see `qa/f8-unit-economics/dev_log.md` |
| 2026-12-19 | Claude (F8 dev) | F8 round 2: PD calibration ×2.5/×4/×1.5 (Flex credit bull only), annualised credit cost, pool-level DLG, Model vs CFO plan + break-even PD multiplier + levers to profit; base now ₹5.19 Cr (CFO plan −₹1.17 Cr) | see `qa/f8-unit-economics/dev_log.md` |
| 2026-12-19 | Claude (F1/F2 re-audit) | F1: holdout AUC + model card (synthetic), PD ×2.5 calibration shown, bureau/KYC/AA stubs + rules, 'Eligible with partner NBFCs (indicative)', APPROVED_STARTER (30–89 days, ₹5–15k), refund/outage hygiene in features. F2: KFS hash at accept, required idempotency key, bureau EMIs in FOIR, UPI-Autopay mandate step + failure, disbursal-to-biller basis, salary fallback | see `qa/f1-underwriting/dev_log.md`, `qa/f2-checkout/dev_log.md` |
| 2026-12-19 | Claude (F9 dev) | F9 Credit Limit Ladder (engine, endpoint, Merchant card, Risk policy table, 9 tests); polish: F4 demo force-review toggle, F6 standby-bridge wording + 'days in total', F8 single net-per-loan definition + DLG cash | see `qa/f9-ladder/dev_log.md` |
| 2026-12-19 | Claude (F9 dev) | F9 round 2: score-band × conservative-sales caps, CFO-plan economics gate, on-time vs the expected schedule, pause on any crunch / 20% run-rate drop with progress saved, seasonal growth excluded, downgrade = next draw only; 12 ladder tests | see `qa/f9-ladder/dev_log.md` |
| 2026-12-19 | Claude (F9 dev) | F9 round 3: on-time = ≥ 95% of due on actual sales, low sales pause only, downgrade only on real failures, PAUSED at Entry, what-if simulator (endpoint + card sliders) | see `qa/f9-ladder/dev_log.md` |
