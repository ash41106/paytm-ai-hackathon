"""Paytm PulseCredit: FastAPI entrypoint."""
from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

import checkout_engine
import database as db
import flex_edi_engine
import kfs_engine
import unit_economics
from data_generator import PERSONAS, daily_settlements
from feature_engine import compute_features, forecast_14d
from fraud_graph import analyze_fraud
from scorecard_ml import apr_for, counterfactuals, decide, get_scorecard
from security import (RateLimitMiddleware, SecurityHeadersMiddleware, get_role, mask_upi, masked_profile,
                      require_consent, require_role)

MERCHANT_IDS = ("kirana_ramesh", "electronics_priya", "fraud_vikram")
MerchantId = Literal["kirana_ramesh", "electronics_priya", "fraud_vikram"]
SubjectId = Literal["kirana_ramesh", "electronics_priya", "fraud_vikram", "consumer_arjun"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    get_scorecard()  # train the model at startup
    for m in MERCHANT_IDS:  # warm the caches so the first demo click is instant
        analyze_fraud(m)
        forecast_14d(m)
    yield


app = FastAPI(title="Paytm PulseCredit API", version="1.0.0", lifespan=lifespan,
              description="AI cash-flow underwriting, circular-trading detection, Flex-EDI and an RBI-compliant multi-lender LSP engine")
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware, limit=100, window=60)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-Role"],
                   expose_headers=["X-RateLimit-Remaining"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConsentToggle(Strict):
    subject_id: SubjectId
    action: Literal["grant", "revoke"]


class FlexSimRequest(Strict):
    merchant_id: MerchantId
    flex_pct: Optional[float] = Field(None, ge=5, le=15)  # None: merchant-calibrated default
    principal: Optional[float] = Field(None, gt=0, le=500000)
    apr_pct: Optional[float] = Field(None, ge=10, le=36)
    tenure_days: int = Field(90, ge=30, le=365)
    floor: float = Field(150, ge=0, le=1000)
    cap: float = Field(2000, ge=500, le=10000)


class KfsAccept(Strict):
    merchant_id: MerchantId
    lender_id: Literal["hero_fincorp", "aditya_birla", "smfg_india"]
    flex_pct: Optional[float] = Field(None, ge=5, le=15)
    cooling_off_acknowledged: bool


class CheckoutRequest(Strict):
    user_id: Literal["consumer_arjun"]
    merchant_category: Literal["Electricity Bill", "Flight Booking", "Hospital"]
    checkout_amount: float = Field(..., gt=0, le=200000)


class EconomicsRequest(Strict):
    active_soundbox_merchants: int = Field(3_000_000, ge=1000, le=20_000_000)
    eligible_pct: float = Field(35, gt=0, le=100)
    offer_conversion_pct: float = Field(12, gt=0, le=100)
    avg_loan_ticket_inr: float = Field(75000, ge=5000, le=1_000_000)
    flex_edi_npa_reduction_bps: float = Field(180, ge=0, le=550)
    fraud_graph_prevention_pct: float = Field(85, ge=0, le=100)


# ---------------- core pipeline ----------------
def underwrite_profile(feats: dict, fraud: dict) -> dict:
    """Score + policy decision for any feature/fraud profile (pure; used by the API and the tests)."""
    res = get_scorecard().evaluate(feats, fraud)
    d = decide(feats, fraud, res["score"])
    return {"features": feats, "fraud": fraud, "score": res, "limit": d["limit"], "apr": d["apr"],
            "decision": d["decision"], "rejection": d["rejection"]}


def _underwrite(mid: str) -> dict:
    return underwrite_profile(compute_features(mid), analyze_fraud(mid))


def _flex(mid: str, uw: dict, flex_pct: Optional[float] = None, principal: Optional[float] = None, apr: Optional[float] = None,
          tenure: int = 90, floor: float = 150, cap: float = 2000) -> dict:
    p = principal or (uw["limit"] if uw["limit"] > 0 else 50000)
    sim = flex_edi_engine.simulate(list(daily_settlements(mid).values), p, apr or uw["apr"] or apr_for(uw["score"]["score"]), tenure, flex_pct, floor, cap)
    sim["hypothetical"] = uw["limit"] == 0 and principal is None
    return sim


@app.get("/api/health")
def health():
    sc = get_scorecard()
    return {"status": "ok", "model_version": sc.version, "train_auc": sc.train_auc, "audit_chain": db.verify_chain()}


@app.get("/api/personas")
def personas(role: str = Depends(get_role)):
    return [{k: v for k, v in (masked_profile(p) if role == "RISK_OFFICER" else p).items() if k not in ("pan",)}
            | {"pan_masked": masked_profile(p)["pan"]} for p in PERSONAS.values()]


@app.get("/api/consent/{subject_id}")
def consent_get(subject_id: SubjectId):
    return db.consent_status(subject_id)


@app.post("/api/consent/toggle")
def consent_toggle(body: ConsentToggle):
    return db.record_consent(body.subject_id, body.action)


@app.get("/api/merchant/{merchant_id}/analyze")
def analyze(merchant_id: MerchantId, role: str = Depends(get_role)):
    t0 = time.perf_counter()
    consent = require_consent(merchant_id)
    uw = _underwrite(merchant_id)
    persona = PERSONAS[merchant_id]
    feats, fraud, sr = uw["features"], uw["fraud"], uw["score"]
    cfs = counterfactuals(get_scorecard(), feats, fraud, sr["score"], uw["limit"], uw["decision"])
    offers = kfs_engine.offer_menu(sr["score"], uw["limit"], apr_for(sr["score"]), feats["cashflow_volatility_index"],
                                   fraud["is_fraud_flagged"], decline_title=(uw["rejection"] or {}).get("title"),
                                   tenure_for=_tenure_fn(merchant_id))
    reasons_txt = [r["text"] for r in sr["reason_codes"]]
    subject = mask_upi(persona["upi"])
    # By design every credit decision SHOWN to a borrower is logged (RBI digital-lending audit trail: the reason codes
    # the merchant saw must be reproducible). One row per subject per unchanged decision per UTC day; any change in
    # score or decision is logged immediately.
    did = db.recent_decision("UNDERWRITING_DECISION", subject, sr["score"], uw["decision"], within_s=None)
    if did is None:
        did = db.append_audit("UNDERWRITING_DECISION", subject, model_version=sr["model_version"],
                              score=sr["score"], decision=uw["decision"], reason_codes=reasons_txt,
                              consent_hash=consent["consent_hash"],
                              details={"limit_inr": uw["limit"], "apr_pct": uw["apr"], "pd": sr["probability_of_default"]})
        if fraud["is_fraud_flagged"]:
            db.append_audit("FRAUD_FLAG", subject, model_version="fraud-graph-scc-v1.1",
                            score=int(fraud["circular_fraud_score"]), decision="BLOCK", reason_codes=fraud["evidence"],
                            consent_hash=consent["consent_hash"], details={"loops": fraud["cycle_count"]})
    fraud_public = {k: v for k, v in fraud.items() if k != "graph"}
    rejection = uw["rejection"]
    return {
        "decision_id": did,
        "merchant": masked_profile(persona) if role == "RISK_OFFICER" else {**persona, "pan": masked_profile(persona)["pan"]},
        "consent": {"hash": consent["consent_hash"], "purpose_code": consent["purpose_code"], "expires_at": consent["expires_at"]},
        "features": feats,
        "fraud": fraud_public,
        "scorecard": sr,
        "decision": uw["decision"],
        "approved_limit": uw["limit"],
        "base_apr_pct": uw["apr"],
        "rejection": rejection,
        "counterfactuals": cfs,
        "offers": offers,
        "forecast": forecast_14d(merchant_id),
        "flex_edi": _flex(merchant_id, uw),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }


@app.post("/api/flex-edi/simulate")
def flex_simulate(body: FlexSimRequest):
    require_consent(body.merchant_id)
    uw = _underwrite(body.merchant_id)
    return _flex(body.merchant_id, uw, body.flex_pct, body.principal, body.apr_pct, body.tenure_days, body.floor, body.cap)


def _tenure_fn(mid: str):
    s = list(daily_settlements(mid).values)
    return lambda p, apr: flex_edi_engine.expected_tenure(s, p, apr, flex_edi_engine.calibrate_flex_pct(s, p, apr))


def _kfs_for(merchant_id: str, lender_id: str, flex_pct: Optional[float], decision_id: str) -> dict:
    uw = _underwrite(merchant_id)
    offers = kfs_engine.offer_menu(uw["score"]["score"], uw["limit"], apr_for(uw["score"]["score"]),
                                   uw["features"]["cashflow_volatility_index"], uw["fraud"]["is_fraud_flagged"])
    offer = next(o for o in offers if o["lender_id"] == lender_id)
    if not offer["eligible"]:
        raise HTTPException(status_code=409, detail=f"Not eligible with this lender: {offer['ineligible_reason']}")
    persona = {**PERSONAS[merchant_id], "upi_masked": mask_upi(PERSONAS[merchant_id]["upi"])}
    s = list(daily_settlements(merchant_id).values)
    pct = flex_pct if flex_pct is not None else flex_edi_engine.calibrate_flex_pct(s, offer["principal"], offer["apr_pct"])
    days = flex_edi_engine.expected_tenure(s, offer["principal"], offer["apr_pct"], pct)
    return kfs_engine.build_kfs(persona, offer, pct, 150, 2000, decision_id, days, flex_edi_engine.MAX_TENURE_DAYS)


@app.get("/api/kfs/{merchant_id}/{lender_id}")
def kfs_get(merchant_id: MerchantId, lender_id: Literal["hero_fincorp", "aditya_birla", "smfg_india"],
            flex_pct: Optional[float] = None):
    if flex_pct is not None and not 5 <= flex_pct <= 15:
        raise HTTPException(status_code=422, detail="flex_pct must be between 5 and 15")
    require_consent(merchant_id)
    return _kfs_for(merchant_id, lender_id, flex_pct, "PREVIEW-" + str(int(time.time())))


@app.post("/api/kfs/accept")
def kfs_accept(body: KfsAccept):
    consent = require_consent(body.merchant_id)
    if not body.cooling_off_acknowledged:
        raise HTTPException(status_code=422, detail="You must acknowledge the 3-day cooling-off / look-up period")
    kfs = _kfs_for(body.merchant_id, body.lender_id, body.flex_pct, "ACCEPT-" + str(int(time.time())))
    did = db.append_audit("KFS_ACCEPTED", mask_upi(PERSONAS[body.merchant_id]["upi"]), model_version="kfs-engine-v1.0",
                          decision="LOAN_SANCTIONED", consent_hash=consent["consent_hash"],
                          reason_codes=[f"Lender: {kfs['lender']['name']}", f"Flex-EDI {kfs['repayment']['flex_edi_pct']}%",
                                        "Cooling-off acknowledged"],
                          details={"kfs_id": kfs["kfs_id"], "principal": kfs["loan"]["principal_inr"],
                                   "apr": kfs["loan"]["annual_percentage_rate_pct"]})
    return {"status": "SANCTIONED", "decision_id": did, "kfs_id": kfs["kfs_id"],
            "message": f"₹{kfs['loan']['net_disbursed_inr']:,.0f} will be disbursed directly by {kfs['lender']['name']} to your bank account.",
            "cooling_off_ends": kfs["first_due_date"]}


@app.post("/api/checkout/evaluate")
def checkout_evaluate(body: CheckoutRequest):
    consent = require_consent(body.user_id)
    res = checkout_engine.evaluate(body.user_id, body.merchant_category, body.checkout_amount)
    db.append_audit("CHECKOUT_CREDIT", mask_upi(PERSONAS[body.user_id]["upi"]), model_version="checkout-affordability-v1.0",
                    decision=res["decision"], consent_hash=consent["consent_hash"],
                    reason_codes=[c["check"] for c in res["checks"] if not c["pass"]] or ["All affordability checks passed"],
                    details={"amount": body.checkout_amount, "category": body.merchant_category, "latency_ms": res["latency_ms"]})
    return res


@app.post("/api/economics/simulate")
def economics(body: EconomicsRequest):
    return unit_economics.simulate(**body.model_dump())


@app.get("/api/risk/fraud-graph")
def risk_fraud_graph(merchant_id: MerchantId, role: str = Depends(require_role("RISK_OFFICER"))):
    require_consent(merchant_id)
    return analyze_fraud(merchant_id)


@app.get("/api/risk/audit-logs")
def risk_audit(limit: int = 60, role: str = Depends(require_role("RISK_OFFICER"))):
    limit = max(1, min(limit, 500))
    return {"chain": db.verify_chain(), "logs": db.list_audit(limit), "consents": db.list_consents(30)}


@app.exception_handler(KeyError)
async def key_error(_: Request, exc: KeyError):
    return JSONResponse({"detail": f"Unknown id {exc}"}, status_code=404)
