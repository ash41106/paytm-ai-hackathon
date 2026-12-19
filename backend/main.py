"""Paytm PulseCredit: FastAPI entrypoint."""
from __future__ import annotations

import os
import sqlite3
import time
import uuid
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated, Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

import bureau_stub
import checkout_engine
import collections_engine
import database as db
import flex_edi_engine
import kfs_engine
import ladder_engine
import unit_economics
from data_generator import CATEGORY_SHAPES, DAYS, PERSONAS, START_DATE, daily_settlements, get_transactions, register_merchant
from feature_engine import compute_features
from forecast_engine import forecast_14d
import forecast_engine
from fraud_graph import analyze_fraud
from scorecard_ml import PD_CALIBRATION_MULT, apr_for, counterfactuals, decide, get_scorecard
from security import (DEMO_PIN, DEMO_USERS, RateLimitMiddleware, SecurityHeadersMiddleware, check_owner, current_user,
                      issue_token, mask_upi, masked_profile, require_consent, require_role, require_staff, require_user,
                      mask_mobile, tokenize)

MERCHANT_IDS = ("kirana_ramesh", "electronics_priya", "fraud_vikram")


def _known_merchant(v: str) -> str:
    """Demo personas plus every self-serve merchant whose business is linked."""
    if PERSONAS.get(v, {}).get("type") != "merchant":
        raise ValueError("unknown merchant")
    return v


def _known_subject(v: str) -> str:
    if v not in PERSONAS:
        raise ValueError("unknown data principal")
    return v


MerchantId = Annotated[str, Field(max_length=40), AfterValidator(_known_merchant)]
SubjectId = Annotated[str, Field(max_length=40), AfterValidator(_known_subject)]


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    for u in db.users_with_business():  # self-serve merchants survive a restart
        register_merchant(u["user_id"], _persona_profile(u))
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
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type", "Authorization"],
                   expose_headers=["X-RateLimit-Remaining"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConsentToggle(Strict):
    subject_id: SubjectId
    action: Literal["grant", "revoke"]
    notice_version: str = Field("v1.0", pattern=r"^v\d+\.\d+$")
    language: Literal["en", "hi"] = "en"
    channel: Literal["app", "soundbox", "web"] = "app"


class Login(Strict):
    username: Literal["kirana_ramesh", "electronics_priya", "fraud_vikram", "consumer_arjun", "risk.officer.1", "risk.officer.2"]
    pin: str = Field(..., pattern=r"^\d{4}$")


APR_MIN, APR_MAX = 10.0, 36.0


class FlexSimRequest(Strict):
    merchant_id: MerchantId
    flex_pct: Optional[float] = Field(None, ge=5, le=15)  # None: merchant-calibrated default
    principal: Optional[float] = Field(None, gt=0, le=500000)
    apr_pct: Optional[float] = Field(None, ge=10, le=36)
    tenure_days: int = Field(90, ge=30, le=365)
    floor: float = Field(150, ge=0, le=1000)
    cap: float = Field(2000, ge=500, le=10000)

    @model_validator(mode="after")
    def _cap_at_least_floor(self):
        if self.cap < self.floor:
            raise ValueError(f"cap (₹{self.cap:g}) must be greater than or equal to floor (₹{self.floor:g})")
        return self


class KfsAccept(Strict):
    merchant_id: MerchantId
    lender_id: Literal["hero_fincorp", "aditya_birla", "smfg_india"]
    flex_pct: Optional[float] = Field(None, ge=5, le=15)
    cooling_off_acknowledged: bool
    kfs_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")  # the hash of the KFS the borrower was shown
    amount_inr: Optional[int] = Field(None, ge=1000, le=500000)  # a right-sized amount below the limit (proactive offer)
    product: Literal["flex", "bridge"] = "flex"


ConsumerId = Literal["consumer_arjun"]


class CheckoutRequest(Strict):
    user_id: ConsumerId
    merchant_category: Literal["Electricity Bill", "Flight Booking", "Hospital"]
    checkout_amount: float = Field(..., gt=0, le=200000)
    n_instalments: int = Field(checkout_engine.DEFAULT_SPLIT, ge=3, le=checkout_engine.MAX_SPLIT)


class CheckoutAccept(CheckoutRequest):
    kfs_acknowledged: bool  # KFS read + 3-day cooling-off understood: mandatory
    idempotency_key: str = Field(..., pattern=r"^[A-Za-z0-9_-]{8,64}$")  # required: one per checkout session
    kfs_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")             # the KFS the borrower was shown
    simulate_mandate_failure: bool = False                              # demo: UPI-Autopay mandate declined


class CheckoutReset(Strict):
    user_id: ConsumerId
    approval_id: Optional[int] = Field(None, ge=1)


class EconomicsRequest(Strict):
    scenario: Literal["bear", "base", "bull"] = "base"
    active_soundbox_merchants: int = Field(3_000_000, ge=1000, le=20_000_000)
    eligible_pct: float = Field(35, gt=0, le=100)
    offer_conversion_pct: float = Field(12, gt=0, le=100)
    avg_loan_ticket_inr: float = Field(62_500, ge=5000, le=500_000)
    tenure_days: float = Field(93, ge=7, le=365)
    repeat_pct: float = Field(50, ge=0, le=100)
    apr_pct: float = Field(23.31, ge=10, le=36)
    lender_fee_pct: float = Field(2.21, ge=0, le=5)
    fee_share_pct: float = Field(60, ge=0, le=100)
    interest_share_pct: float = Field(8, ge=0, le=50)
    collection_fee_pct: float = Field(0.5, ge=0, le=3)
    bridge_share_pct: float = Field(10, ge=0, le=100)
    dlg_pct: float = Field(3, ge=0, le=5)  # RBI DLG cap 5%
    lgd_pct: float = Field(65, ge=0, le=100)
    pd_multiplier: float = Field(PD_CALIBRATION_MULT, gt=0, le=6)   # scorecard PDs × 2.5 until live vintages (synthetic training)
    flex_loss_reduction_pct: float = Field(0, ge=0, le=60)  # no Flex credit in the base case
    cost_to_serve_inr: float = Field(500, ge=0, le=5000)
    fraud_graph_prevention_pct: float = Field(85, ge=0, le=100)  # illustrative section only


# ---------------- core pipeline ----------------
def underwrite_profile(feats: dict, fraud: dict, bureau: dict | None = None, kyc: dict | None = None) -> dict:
    """Score + policy decision for any feature/fraud profile (pure; used by the API and the tests).
    `bureau` / `kyc` are plug-in inputs (stubs in the demo, see bureau_stub.py)."""
    res = get_scorecard().evaluate(feats, fraud)
    bureau = bureau if bureau is not None else bureau_stub.bureau_pull("")
    kyc = kyc if kyc is not None else bureau_stub.kyc_check("")
    d = decide(feats, fraud, res["score"], bureau, kyc)
    return {"features": feats, "fraud": fraud, "score": res, "limit": d["limit"], "apr": d["apr"],
            "decision": d["decision"], "rejection": d["rejection"], "bureau": bureau, "kyc": kyc,
            "data_sources": bureau_stub.reason_lines(bureau, kyc) + [bureau_stub.aa_statement("")["source"]]}


def _with_review(mid: str, fraud: dict) -> dict:
    """Apply a human review outcome to a REFER: CLEAR releases the hold, DECLINE turns it into a fraud decline.
    It applies only while the engine still says REFER on the same model version AND the same evidence score as the
    reviewed case (new evidence re-opens a case; a new BLOCK is never overridden)."""
    if fraud.get("decision") != "REFER":
        return fraud
    o = db.latest_review_outcome(mid)
    if not o or o["model_version"] != fraud["model_version"] or abs(o["case_score"] - fraud["circular_fraud_score"]) > 0.05:
        return fraud
    note = f"Manual review {o['outcome']} by {o['reviewer']} on {o['resolved_at'][:10]}"
    if o["outcome"] == "CLEAR":
        return {**fraud, "refer_for_review": False, "review_outcome": o, "evidence": fraud["evidence"] + [note]}
    return {**fraud, "refer_for_review": False, "is_fraud_flagged": True, "review_outcome": o,
            "evidence": fraud["evidence"] + [note]}


def _demo_forced_review(mid: str, fraud: dict) -> dict:
    """Demo toggle (non-production): force a fraud REFER so the under-review flow can be shown live."""
    if not db.demo_flag(mid, "force_review") or fraud.get("decision") == "BLOCK":
        return fraud
    rc = [{"code": "FG00_DEMO", "text": "Review forced by the demo toggle (not a model finding)"}]
    return {**fraud, "decision": "REFER", "refer_for_review": True, "is_fraud_flagged": False,
            "reason_codes": rc + fraud.get("reason_codes", []), "evidence": [rc[0]["text"]] + fraud.get("evidence", [])}


def _underwrite(mid: str) -> dict:
    return underwrite_profile(compute_features(mid), _with_review(mid, _demo_forced_review(mid, analyze_fraud(mid))))


@lru_cache(maxsize=512)
def _history(mid: str) -> tuple[list[tuple], dict]:
    """Cleaned daily settlement series (dedupe, refund netting, outage days dropped) used by every replay."""
    days = [START_DATE + timedelta(days=i) for i in range(DAYS)]
    return collections_engine.clean_daily(get_transactions(mid), PERSONAS[mid]["upi"], days)


def _settlements(mid: str) -> list[float]:
    return [a for _, a in _history(mid)[0]]


def _flex(mid: str, uw: dict, flex_pct: Optional[float] = None, principal: Optional[float] = None, apr: Optional[float] = None,
          tenure: int = 90, floor: float = 150, cap: float = 2000) -> dict:
    p = principal or (uw["limit"] if uw["limit"] > 0 else 50000)
    rate = apr or uw["apr"] or apr_for(uw["score"]["score"])
    rate = min(max(rate, APR_MIN), APR_MAX)  # a declined merchant's illustrative APR stays inside the product's bounds
    sim = flex_edi_engine.simulate(_settlements(mid), p, rate, tenure, flex_pct, floor, cap)
    sim["data_hygiene"] = _history(mid)[1]
    sim["hypothetical"] = uw["limit"] == 0 and principal is None
    return sim


@app.get("/api/health")
def health():
    sc = get_scorecard()
    return {"status": "ok", "model_version": sc.version, "train_auc": sc.train_auc, "audit_chain": db.verify_chain()}


@app.post("/api/auth/login")
def login(body: Login, request: Request):
    """DEMO login (persona picker). Disabled in production, where the Paytm app session / OIDC issues the token.
    Failed PINs are throttled per username + client IP with a progressive delay (never a global account lock)."""
    if os.environ.get("PULSE_ENV", "demo").lower() == "production":
        raise HTTPException(status_code=404, detail="Demo login is disabled in production")
    ip = request.client.host if request.client else "unknown"
    wait_until = db.login_locked_until(body.username, ip)
    if wait_until:  # checked BEFORE the PIN, so the throttle cannot be probed
        secs = max(1, int((datetime.fromisoformat(wait_until) - db._now()).total_seconds()) + 1)
        raise HTTPException(status_code=429, detail=f"Too many failed attempts from this device: try again in {secs} s",
                            headers={"Retry-After": str(secs)})
    if body.pin != DEMO_PIN:
        r = db.login_failed(body.username, ip)
        raise HTTPException(status_code=401, detail="Invalid credentials" + (f"; next attempt allowed in {r['delay_s']} s" if r["delay_s"] else ""))
    db.login_succeeded(body.username, ip)
    u = DEMO_USERS[body.username]
    token = issue_token(body.username, u["role"], u["merchant_id"])
    return {"access_token": token, "token_type": "bearer", "expires_in": 1800, "sub": body.username, **u}


@app.get("/api/auth/me")
def whoami(user: dict = Depends(require_user)):
    acct = db.user_get(user["sub"])
    return user | ({"account": _account_view(acct)} if acct else {})


# ---------- self-serve accounts: mobile + OTP sign-up, MPIN login, business onboarding ----------
Mobile = Annotated[str, Field(pattern=r"^[6-9]\d{9}$")]


class OtpSend(Strict):
    mobile: Mobile
    purpose: Literal["signup", "reset"] = "signup"


class Signup(Strict):
    mobile: Mobile
    otp: str = Field(..., pattern=r"^\d{6}$")
    name: str = Field(..., min_length=2, max_length=60, pattern=r"^[^<>{}]+$")
    mpin: str = Field(..., pattern=r"^\d{4}$")
    language: Literal["en", "hi"] = "hi"


class MpinLogin(Strict):
    mobile: Mobile
    mpin: str = Field(..., pattern=r"^\d{4}$")


class MpinReset(Strict):
    mobile: Mobile
    otp: str = Field(..., pattern=r"^\d{6}$")
    mpin: str = Field(..., pattern=r"^\d{4}$")


SALES_BANDS = {"lt50k": 35000, "50k_1l": 75000, "1l_3l": 180000, "3l_10l": 550000, "gt10l": 1200000}


class BusinessLink(Strict):
    business: str = Field(..., min_length=2, max_length=80, pattern=r"^[^<>{}]+$")
    category_key: Literal["kirana", "food", "pharmacy", "clothing", "electronics", "services", "other"]
    city: str = Field(..., min_length=2, max_length=60, pattern=r"^[^<>{}]+$")
    sales_band: Literal["lt50k", "50k_1l", "1l_3l", "3l_10l", "gt10l"]
    soundbox_id: Optional[str] = Field(None, pattern=r"^[A-Za-z0-9-]{4,24}$")


class LanguagePref(Strict):
    language: Literal["en", "hi"]


def _persona_profile(acct: dict) -> dict:
    b = acct["business"]
    return {"name": acct["name"], "business": b["business"], "city": b["city"], "category_key": b["category_key"],
            "upi": f"{acct['user_id']}@paytm", "mobile": "+91" + acct["mobile"], "soundbox_id": b.get("soundbox_id"),
            "monthly_sales": SALES_BANDS[b["sales_band"]], "self_serve": True}


def _account_view(acct: dict) -> dict:
    b = acct["business"]
    return {"user_id": acct["user_id"], "name": acct["name"], "mobile_masked": mask_mobile("+91" + acct["mobile"]),
            "language": acct["language"], "onboarded": b is not None,
            "business": None if b is None else {**b, "category": CATEGORY_SHAPES[b["category_key"]]["label"]}}


def _session(acct: dict) -> dict:
    token = issue_token(acct["user_id"], "MERCHANT", acct["user_id"])
    return {"access_token": token, "token_type": "bearer", "expires_in": 1800, "sub": acct["user_id"],
            "role": "MERCHANT", "merchant_id": acct["user_id"], "account": _account_view(acct)}


def _sandbox() -> bool:
    return os.environ.get("PULSE_ENV", "demo").lower() != "production"


@app.post("/api/auth/otp/send")
def otp_send(body: OtpSend, request: Request):
    """Sends a 6-digit OTP by SMS (gateway stub). Outside production the code is returned as `dev_otp` so the flow
    can be tried without an SMS provider; in production it is only ever sent by SMS."""
    exists = db.user_by_mobile(body.mobile) is not None
    if body.purpose == "signup" and exists:
        raise HTTPException(status_code=409, detail={"code": "ACCOUNT_EXISTS", "message": "This mobile number already has an account. Please log in."})
    if body.purpose == "reset" and not exists:
        raise HTTPException(status_code=404, detail={"code": "NO_ACCOUNT", "message": "No account for this mobile number."})
    code = db.otp_issue(body.mobile)
    if code is None:
        raise HTTPException(status_code=429, detail="Too many OTPs for this number: try again in an hour", headers={"Retry-After": "3600"})
    out = {"sent": True, "expires_in": db.OTP_TTL_S, "channel": "sms"}
    if _sandbox():
        out["dev_otp"] = code
    return out


def _check_otp(mobile: str, otp: str) -> None:
    r = db.otp_verify(mobile, otp)
    if r != "ok":
        msg = {"expired": "OTP expired. Please request a new one.", "invalid": "Wrong OTP. Please check and try again.",
               "locked": "Too many wrong attempts. Please request a new OTP."}[r]
        raise HTTPException(status_code=400, detail={"code": f"OTP_{r.upper()}", "message": msg})


@app.post("/api/auth/signup")
def signup(body: Signup):
    _check_otp(body.mobile, body.otp)
    acct = db.user_create(body.mobile, body.name.strip(), body.mpin, body.language)
    if acct is None:
        raise HTTPException(status_code=409, detail={"code": "ACCOUNT_EXISTS", "message": "This mobile number already has an account. Please log in."})
    return _session(acct)


@app.post("/api/auth/login-mobile")
def login_mobile(body: MpinLogin, request: Request):
    """MPIN login for self-serve accounts, with the same per-number + IP progressive throttle as staff login."""
    ip = request.client.host if request.client else "unknown"
    key = "mob:" + body.mobile
    wait_until = db.login_locked_until(key, ip)
    if wait_until:
        secs = max(1, int((datetime.fromisoformat(wait_until) - db._now()).total_seconds()) + 1)
        raise HTTPException(status_code=429, detail=f"Too many wrong MPINs: try again in {secs} s", headers={"Retry-After": str(secs)})
    acct = db.user_check_mpin(body.mobile, body.mpin)
    if not acct:
        r = db.login_failed(key, ip)
        raise HTTPException(status_code=401, detail="Mobile number or MPIN is wrong" + (f". Next try in {r['delay_s']} s" if r["delay_s"] else ""))
    db.login_succeeded(key, ip)
    return _session(acct)


@app.post("/api/auth/mpin/reset")
def mpin_reset(body: MpinReset):
    _check_otp(body.mobile, body.otp)
    if not db.user_set_mpin(body.mobile, body.mpin):
        raise HTTPException(status_code=404, detail={"code": "NO_ACCOUNT", "message": "No account for this mobile number."})
    db.append_audit("MPIN_RESET", db.user_by_mobile(body.mobile)["user_id"], decision="OK")
    return _session(db.user_by_mobile(body.mobile))


@app.post("/api/onboarding/business")
def onboarding_business(body: BusinessLink, user: dict = Depends(require_user)):
    """Links the shop. In production this pulls the Soundbox settlement ledger for the linked device / UPI handle;
    here a sandbox feed builds the 90-day history (see data_generator.register_merchant)."""
    acct = db.user_get(user["sub"])
    if not acct:
        raise HTTPException(status_code=403, detail="Only a self-serve account can link a business")
    db.user_set_business(acct["user_id"], body.model_dump())
    acct = db.user_get(acct["user_id"])
    register_merchant(acct["user_id"], _persona_profile(acct))
    return {"account": _account_view(acct), "data_source": "sandbox_feed"}


@app.post("/api/me/language")
def set_language(body: LanguagePref, user: dict = Depends(require_user)):
    if db.user_get(user["sub"]):
        db.user_set_language(user["sub"], body.language)
    return {"language": body.language}


PUBLIC_PERSONA_FIELDS = ("name", "business", "city", "category", "type", "tagline", "soundbox_id")


@app.get("/api/personas")
def personas(user: Optional[dict] = Depends(current_user)):
    """Minimal directory for the persona picker: display fields + a pseudonymous token; no UPI, mobile or PAN.
    A logged-in principal also gets its own masked handle."""
    out = []
    for pid, p in PERSONAS.items():
        row = {k: p[k] for k in PUBLIC_PERSONA_FIELDS if k in p} | {"id": pid, "subject_token": tokenize(p["upi"])}
        if user and (user["role"] == "RISK_OFFICER" or user.get("merchant_id") == pid):
            row["upi_masked"] = mask_upi(p["upi"])
        out.append(row)
    return out


@app.get("/api/consent/{subject_id}")
def consent_get(subject_id: SubjectId, user: Optional[dict] = Depends(current_user)):
    check_owner(user, subject_id)
    return db.consent_status(subject_id)


@app.post("/api/consent/toggle")
def consent_toggle(body: ConsentToggle, user: Optional[dict] = Depends(current_user)):
    """Only the data principal's own token can grant or revoke (staff cannot consent on a merchant's behalf)."""
    check_owner(user, body.subject_id, allow_staff=False)
    return db.record_consent(body.subject_id, body.action, body.notice_version, body.language, body.channel, user["sub"])


@app.get("/api/merchant/{merchant_id}/analyze")
def analyze(merchant_id: MerchantId, user: Optional[dict] = Depends(current_user)):
    t0 = time.perf_counter()
    check_owner(user, merchant_id)
    if db.is_erased(merchant_id):
        raise HTTPException(status_code=410, detail="This data principal's personal data was erased (DPDP)")
    role = user["role"]
    consent = require_consent(merchant_id)
    uw = _underwrite(merchant_id)
    persona = PERSONAS[merchant_id]
    feats, fraud, sr = uw["features"], uw["fraud"], uw["score"]
    cfs = counterfactuals(get_scorecard(), feats, fraud, sr["score"], uw["limit"], uw["decision"])
    offers = kfs_engine.offer_menu(sr["score"], uw["limit"], apr_for(sr["score"]), feats["cashflow_volatility_index"],
                                   fraud["is_fraud_flagged"], decline_title=(uw["rejection"] or {}).get("title"),
                                   plan_for=_plan_fn(merchant_id), under_review=bool(fraud.get("refer_for_review")),
                                   plan_at=_plan_at_fn(merchant_id))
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
        if fraud.get("refer_for_review"):
            db.append_audit("FRAUD_REFER", subject, model_version=fraud["model_version"],
                            score=int(fraud["circular_fraud_score"]), decision="REFER", reason_codes=fraud["evidence"],
                            consent_hash=consent["consent_hash"], details={"signals": fraud["signals"]})
        if fraud["is_fraud_flagged"]:
            db.append_audit("FRAUD_FLAG", subject, model_version=fraud["model_version"],
                            score=int(fraud["circular_fraud_score"]), decision="BLOCK", reason_codes=fraud["evidence"],
                            consent_hash=consent["consent_hash"], details={"loops": fraud["cycle_count"]})
    if fraud.get("refer_for_review"):  # idempotent: one OPEN case per merchant
        db.enqueue_review(merchant_id, subject, fraud["model_version"], fraud["circular_fraud_score"],
                          [f"{r['code']}: {r['text']}" for r in fraud["reason_codes"]] or fraud["evidence"])
    # one lender everywhere: the slider, headline card and KFS default to the eligible offer with the lowest all-in APR
    priced = next((o for o in offers if o["eligible"] and "Lowest all-in APR" in o["badges"]), None)
    flex_view = _flex(merchant_id, uw, principal=priced["principal"], apr=priced["apr_pct"]) if priced else _flex(merchant_id, uw)
    fraud_public = {k: v for k, v in fraud.items() if k != "graph"}
    rejection = uw["rejection"]
    return {
        "decision_id": did,
        # the owner sees its own profile (with DPDP corrections, PAN masked); staff see masked identifiers only
        "merchant": masked_profile(persona) if role == "RISK_OFFICER"
        else {**persona, **db.corrections(merchant_id), "pan": masked_profile(persona)["pan"]},
        "consent": {"hash": consent["consent_hash"], "purpose_code": consent["purpose_code"], "expires_at": consent["expires_at"]},
        "features": feats,
        "fraud": fraud_public,
        "scorecard": sr,
        "decision": uw["decision"],
        "decision_basis": ("Eligible with partner NBFCs (indicative): the lender's own credit decision at KFS acceptance is final."
                           if uw["limit"] > 0 else None),
        "data_sources": uw["data_sources"],
        "approved_limit": uw["limit"],
        "base_apr_pct": uw["apr"],
        "rejection": rejection,
        "counterfactuals": cfs,
        "offers": offers,
        "forecast": forecast_14d(merchant_id),
        "proactive_offer": _offer_plan(merchant_id, uw, flex_view),
        "flex_edi": flex_view,
        "priced_lender_id": priced["lender_id"] if priced else None,
        "active_sanction": db.active_sanction(merchant_id),
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }


@app.post("/api/flex-edi/simulate")
def flex_simulate(body: FlexSimRequest, user: Optional[dict] = Depends(current_user)):
    check_owner(user, body.merchant_id)
    require_consent(body.merchant_id)
    uw = _underwrite(body.merchant_id)
    return _flex(body.merchant_id, uw, body.flex_pct, body.principal, body.apr_pct, body.tenure_days, body.floor, body.cap)


def _plan_at_fn(mid: str):
    s = _settlements(mid)
    return lambda p, apr, pct: flex_edi_engine.plan(s, p, apr, pct)


def _plan_fn(mid: str):
    """Offer cards price each lender's loan with the same engine plan (calibrated default %) the KFS uses."""
    s = _settlements(mid)
    return lambda p, apr: flex_edi_engine.plan(s, p, apr, flex_edi_engine.calibrate_flex_pct(s, p, apr))


def _kfs_for(merchant_id: str, lender_id: str, flex_pct: Optional[float], lang: str = "en",
             amount: Optional[int] = None, product: str = "flex") -> dict:
    if product == "bridge":
        return _bridge_kfs(merchant_id, lender_id, amount, lang)
    uw = _underwrite(merchant_id)
    offers = kfs_engine.offer_menu(uw["score"]["score"], uw["limit"], apr_for(uw["score"]["score"]),
                                   uw["features"]["cashflow_volatility_index"], uw["fraud"]["is_fraud_flagged"],
                                   under_review=bool(uw["fraud"].get("refer_for_review")),
                                   plan_for=_plan_fn(merchant_id), plan_at=_plan_at_fn(merchant_id))
    offer = next(o for o in offers if o["lender_id"] == lender_id)
    if not offer["eligible"]:
        raise HTTPException(status_code=409, detail=f"Not eligible with this lender: {offer['ineligible_reason']}")
    if amount is not None:
        if amount > offer["principal"] or amount % 1000:
            raise HTTPException(status_code=422, detail=f"amount must be a multiple of ₹1,000 and at most ₹{offer['principal']:,}")
        offer = {**offer, "principal": amount,
                 "processing_fee_inr": round(amount * offer["processing_fee_pct"] / 100 * 1.18, 2)}
    persona = {**PERSONAS[merchant_id], "upi_masked": mask_upi(PERSONAS[merchant_id]["upi"])}
    hist = _settlements(merchant_id)

    def within_cap(pct: float) -> bool:
        q = flex_edi_engine.plan(hist, offer["principal"], offer["apr_pct"], pct)
        return kfs_engine.all_in_apr(offer["principal"], q["interest"], offer["processing_fee_inr"],
                                     q["expected_days"]) <= kfs_engine.APR_CAP_ALL_IN
    if flex_pct is None:  # default: the calibrated %, stepped down (longer tenure, lower APR) until within the cap
        flex_pct = flex_edi_engine.calibrate_flex_pct(hist, offer["principal"], offer["apr_pct"])
        while flex_pct > flex_edi_engine.FLEX_MIN and not within_cap(flex_pct):
            flex_pct -= flex_edi_engine.FLEX_STEP
    sim = flex_edi_engine.simulate(hist, offer["principal"], offer["apr_pct"], flex_edi_engine.TARGET_TENURE_DAYS, flex_pct)
    # the lender's fee is fixed: a Flex % whose shorter tenure pushes the all-in APR over the cap is not offered
    t = sim["tenure"]
    if kfs_engine.all_in_apr(offer["principal"], t["expected_interest_inr"], offer["processing_fee_inr"],
                             t["expected_days"]) > kfs_engine.APR_CAP_ALL_IN:
        raise HTTPException(status_code=409, detail=f"At {sim['inputs']['flex_pct']}% the all-in APR with this lender would "
                                                    f"exceed {kfs_engine.APR_CAP_ALL_IN:g}%; choose a lower % "
                                                    f"(longer tenure), a larger amount or another lender")
    return kfs_engine.build_kfs(persona, offer, sim, lang=lang)


def _bridge_kfs(merchant_id: str, lender_id: str, amount: Optional[int], lang: str) -> dict:
    """KFS for the proactive Bridge: no processing fee, tenure = the crunch window, interest for the days used, so the
    all-in APR is the lender's simple rate (must be within the cap). Amount <= the offer's upper option."""
    uw = _underwrite(merchant_id)
    sim0 = _flex(merchant_id, uw)
    plan = _offer_plan(merchant_id, uw, sim0)
    o = plan["offer"]
    if not plan["show_offer"] or not o:
        raise HTTPException(status_code=409, detail={"code": "NO_BRIDGE_OFFER", "reasons": plan["suppressed_reasons"]})
    if o["lender_id"] != lender_id:
        raise HTTPException(status_code=409, detail=f"The bridge is offered by {o['lender_name']} only (cheapest compliant lender)")
    amount = amount or o["amount_inr"] or o["upper_amount_inr"]
    if amount % 1000 or amount > o["upper_amount_inr"]:
        raise HTTPException(status_code=422, detail=f"Bridge amount must be a multiple of ₹1,000, at most ₹{o['upper_amount_inr']:,}")
    apr, days = o["apr_pct"], o["tenure_days"]
    if apr > kfs_engine.APR_CAP_ALL_IN:
        raise HTTPException(status_code=409, detail="Bridge rate exceeds the all-in cap")
    offers = kfs_engine.offer_menu(uw["score"]["score"], uw["limit"], apr_for(uw["score"]["score"]),
                                   uw["features"]["cashflow_volatility_index"], uw["fraud"]["is_fraud_flagged"],
                                   plan_for=_plan_fn(merchant_id))
    offer = {**next(x for x in offers if x["lender_id"] == lender_id), "principal": amount, "processing_fee_inr": 0.0,
             "processing_fee_pct": 0.0, "rate_reduced_for_apr_cap": False}
    sim = flex_edi_engine.simulate(_settlements(merchant_id), amount, apr, flex_edi_engine.TARGET_TENURE_DAYS, o["flex_pct"])
    interest = round(amount * apr / 100 * days / 365, 2)
    cont = sim["tenure"]
    overrides = {
        "loan": {"type": "Bridge working-capital loan (no processing fee; Flex-EDI deductions)",
                 "annual_percentage_rate_pct": round(apr, 2), "tenure_days": days, "expected_tenure_days": days,
                 "tenure_note": (f"Bridge window: {days} days, repay by {o['repay_by']}. Early repayment is free and you pay "
                                 f"interest only for the days used. Any balance on {o['repay_by']} continues on Flex-EDI at "
                                 f"{apr}% with no fee (expected {cont['expected_days']} days in total)."),
                 "processing_fee_inr": 0.0,
                 "processing_fee_note": "₹0: waived by the lender for crunch bridges (simulated lender terms); at most "
                                        f"one bridge per {forecast_engine.BRIDGE_MIN_GAP_DAYS} days",
                 "total_interest_inr": interest, "total_amount_payable_inr": round(amount + interest, 2),
                 "net_disbursed_inr": float(amount), "rate_note": None,
                 "scenarios": [
                     {"scenario": f"bridge window ({days} days)", "days": days, "interest_inr": interest,
                      "total_inr": round(amount + interest, 2), "apr_all_in_pct": round(apr, 2)},
                     {"scenario": "balance continues on Flex-EDI (expected; days in total)", "days": cont["expected_days"],
                      "interest_inr": cont["expected_interest_inr"], "total_inr": cont["expected_total_repayable"],
                      "apr_all_in_pct": round(apr, 2)}],
                 "scenario_note": "No fee, simple interest: the all-in APR equals the rate whatever the tenure; "
                                  "you pay more in total only if you keep the money longer."},
        "product": {"code": "BRIDGE", "repay_by": o["repay_by"], "window_days": days, "prepayment": "free, any time"},
    }
    return kfs_engine.build_kfs({**PERSONAS[merchant_id], "upi_masked": mask_upi(PERSONAS[merchant_id]["upi"])},
                                offer, sim, lang=lang, overrides=overrides)


class CollectionsRun(Strict):
    merchant_id: MerchantId
    flex_pct: Optional[float] = Field(None, ge=5, le=15)


@app.post("/api/flex-edi/collections/run")
def flex_collections_run(body: CollectionsRun, role: str = Depends(require_role("RISK_OFFICER"))):
    """Modelled collections over the last 30 days: T+1 payout batches, refund-netted, written to an idempotent ledger
    (re-running inserts nothing), plus backup-mandate and sales-diversion alerts."""
    require_consent(body.merchant_id)
    uw = _underwrite(body.merchant_id)
    sim = _flex(body.merchant_id, uw, body.flex_pct)
    daily, hygiene = _history(body.merchant_id)
    batches = collections_engine.t1_batches(daily[-flex_edi_engine.BACKTEST_DAYS:])
    res = collections_engine.run_collections(body.merchant_id, batches, sim["total_repayable"], sim["inputs"]["flex_pct"],
                                             sim["inputs"]["floor"], sim["inputs"]["cap"])
    ledger = db.record_collections(res["rows"])
    # demo telemetry: no Soundbox heartbeat feed exists, so every non-outage day counts as an active day
    alerts = collections_engine.diversion_alerts(daily, {d for d, _ in daily})
    return {"merchant_id": body.merchant_id, "flex_pct": sim["inputs"]["flex_pct"], "batches": len(batches),
            "ledger": ledger, "rows": res["rows"], "events": res["events"], "diversion_alerts": alerts[:5],
            "diversion_alert_days": len(alerts), "outstanding_inr": res["outstanding_inr"], "data_hygiene": hygiene,
            "modelled": "Rules run on the real transaction stream; escrow split, UPI-Autopay mandate and PA reconciliation are not integrated."}


@app.get("/api/kfs/{merchant_id}/{lender_id}")
def kfs_get(merchant_id: MerchantId, lender_id: Literal["hero_fincorp", "aditya_birla", "smfg_india"],
            flex_pct: Optional[float] = None, lang: Literal["en", "hi"] = "en",
            amount: Optional[int] = Query(None, ge=1000, le=500000),
            product: Literal["flex", "bridge"] = "flex", user: Optional[dict] = Depends(current_user)):
    check_owner(user, merchant_id)
    if flex_pct is not None and not 5 <= flex_pct <= 15:
        raise HTTPException(status_code=422, detail="flex_pct must be between 5 and 15")
    require_consent(merchant_id)
    return _kfs_for(merchant_id, lender_id, flex_pct, lang, amount, product)


@app.post("/api/kfs/accept")
def kfs_accept(body: KfsAccept, user: Optional[dict] = Depends(current_user)):
    """Binding accept: the client sends the sha256 of the KFS it showed; the server recomputes the KFS and refuses
    (409) if anything changed. One ACTIVE sanction per merchant: a retry returns the existing sanction."""
    check_owner(user, body.merchant_id, allow_staff=False)  # only the borrower can accept its own KFS
    consent = require_consent(body.merchant_id)
    if not body.cooling_off_acknowledged:
        raise HTTPException(status_code=422, detail="You must acknowledge the 3-day cooling-off / look-up period")
    existing = db.active_sanction(body.merchant_id)
    if existing:
        return {**existing, "idempotent_replay": True,
                "message": f"You already have an active sanction ({existing['sanction_id']}) with {existing['lender_name']}; "
                           f"no second loan was created."}
    kfs = _kfs_for(body.merchant_id, body.lender_id, body.flex_pct, amount=body.amount_inr, product=body.product)
    if kfs["kfs_sha256"] != body.kfs_sha256:
        raise HTTPException(status_code=409, detail={"code": "KFS_CHANGED", "message": "The terms changed since you viewed "
                                                     "the KFS. Please review the updated KFS before accepting.",
                                                     "kfs_id": kfs["kfs_id"], "kfs_sha256": kfs["kfs_sha256"]})
    subject = mask_upi(PERSONAS[body.merchant_id]["upi"])
    sid = "SAN-" + kfs["kfs_sha256"][:8].upper() + "-" + uuid.uuid4().hex[:6].upper()  # unique per sanction
    letter = kfs_engine.sanction_letter(kfs, sid)
    payload = {"status": "SANCTIONED", "sanction_id": sid, "product": body.product, "kfs_id": kfs["kfs_id"], "kfs_sha256": kfs["kfs_sha256"],
               "lender_name": kfs["lender"]["name"],
               "message": f"Sanctioned (simulated). ₹{kfs['loan']['net_disbursed_inr']:,.0f} would be disbursed directly by "
                          f"{kfs['lender']['name']} to your bank account after e-sign and mandate set-up.",
               "cooling_off_ends": kfs["cooling_off"]["ends_on"],
               "first_deduction_on": kfs["cooling_off"]["first_deduction_on"], "sanction_letter": letter}
    rec, created = db.create_sanction(body.merchant_id, body.lender_id, kfs["kfs_id"], kfs["kfs_sha256"], payload)
    if created:
        db.mark_take_up(body.merchant_id)  # nudge outcome label: taken up
    if not created:  # lost a race with a concurrent accept
        return {**rec, "idempotent_replay": True, "message": f"You already have an active sanction ({rec['sanction_id']})."}
    did = db.append_audit("KFS_ACCEPTED", subject, model_version=kfs_engine.KFS_VERSION,
                          decision="LOAN_SANCTIONED", consent_hash=consent["consent_hash"],
                          reason_codes=[f"Lender: {kfs['lender']['name']}", f"Flex-EDI {kfs['repayment']['flex_edi_pct']}%",
                                        "Cooling-off acknowledged"],
                          details={"kfs_id": kfs["kfs_id"], "kfs_sha256": kfs["kfs_sha256"], "sanction_id": sid,
                                   "principal": kfs["loan"]["principal_inr"], "apr": kfs["loan"]["annual_percentage_rate_pct"]})
    return {**payload, "decision_id": did, "idempotent_replay": False}


class KfsReset(Strict):
    merchant_id: MerchantId
    approval_id: Optional[int] = Field(None, ge=1)


def _four_eyes(action: str, target: str, user: dict, approval_id: Optional[int]) -> dict:
    try:
        r = db.four_eyes(action, target, user["sub"], approval_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown approval")
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    if not r["execute"]:
        db.append_audit("APPROVAL_REQUESTED", target, decision=action, details={"approval_id": r["approval_id"], "by": user["sub"]})
    return r


@app.post("/api/kfs/reset")
def kfs_reset(body: KfsReset, user: dict = Depends(require_staff)):
    """Cancel the merchant's active sanction: maker-checker (two different RISK_OFFICERs), audited."""
    r = _four_eyes("KFS_RESET", body.merchant_id, user, body.approval_id)
    if not r["execute"]:
        return r
    n = db.cancel_sanctions(body.merchant_id)
    db.append_audit("KFS_DEMO_RESET", mask_upi(PERSONAS[body.merchant_id]["upi"]), decision="SANCTION_CANCELLED",
                    details={"cancelled": n, "requested_by": r["requested_by"], "approved_by": r["approved_by"]})
    return {"merchant_id": body.merchant_id, "cancelled": n, "status": "DONE", **{k: r[k] for k in ("requested_by", "approved_by")}}


@app.get("/api/checkout/preapproved")
def checkout_preapproved(user_id: ConsumerId, user: Optional[dict] = Depends(current_user)):
    """The pre-approved line the checkout fetches by itself when it opens (no 'apply' step)."""
    check_owner(user, user_id)
    require_consent(user_id)
    return checkout_engine.pre_approved(user_id, db.open_consumer_loans(user_id))


@app.post("/api/checkout/evaluate")
def checkout_evaluate(body: CheckoutRequest, user: Optional[dict] = Depends(current_user)):
    check_owner(user, body.user_id, allow_staff=False)
    consent = require_consent(body.user_id)
    res = checkout_engine.evaluate(body.user_id, body.merchant_category, body.checkout_amount,
                                   db.open_consumer_loans(body.user_id), body.n_instalments)
    db.append_audit("CHECKOUT_CREDIT", mask_upi(PERSONAS[body.user_id]["upi"]), model_version=res["model_version"],
                    decision=res["decision"], consent_hash=consent["consent_hash"],
                    reason_codes=res["reasons"] or ([res["message"]] if res["message"] else ["All affordability checks passed"]),
                    details={"amount": body.checkout_amount, "category": body.merchant_category, "latency_ms": res["latency_ms"],
                             "apr_pct": (res["offer"] or {}).get("apr_pct")})
    return res


def _sanctioned(loan: dict, decision_id: str, replay: bool) -> dict:
    return {"status": "SANCTIONED", "loan_id": loan["loan_id"], "decision_id": decision_id, "idempotent_replay": replay,
            "credit_amount_inr": loan["principal_inr"], "upfront_today_inr": loan["upfront_inr"], "fee_inr": loan["fee_inr"],
            "apr_pct": loan["apr_pct"], "schedule": loan["schedule"], "cooling_off_ends": loan["cooling_off_ends"],
            "message": f"Bill of ₹{loan['bill_amount_inr']:,.0f} paid in full: ₹{loan['upfront_inr']:,.2f} from your balance, "
                       f"₹{loan['principal_inr']:,.2f} by {checkout_engine.LENDER.split(' (')[0]} directly to the biller."}


@app.post("/api/checkout/accept")
def checkout_accept(body: CheckoutAccept, user: Optional[dict] = Depends(current_user)):
    check_owner(user, body.user_id, allow_staff=False)
    consent = require_consent(body.user_id)
    if not body.kfs_acknowledged:
        raise HTTPException(status_code=422, detail="You must acknowledge the Key Fact Statement and the 3-day cooling-off period")
    if prev := db.loan_by_idempotency_key(body.idempotency_key):
        return _sanctioned(prev, "REPLAY", True)
    # step 1 (simulated): UPI-Autopay mandate for the instalments, authorised with the UPI PIN. Declined -> no loan.
    if body.simulate_mandate_failure:
        db.append_audit("CHECKOUT_MANDATE_FAILED", mask_upi(PERSONAS[body.user_id]["upi"]), decision="NO_LOAN",
                        consent_hash=consent["consent_hash"], details={"amount": body.checkout_amount, "category": body.merchant_category})
        raise HTTPException(status_code=409, detail={"code": "MANDATE_FAILED", "message": "The UPI-Autopay mandate was not "
                                                     "authorised, so no loan was created. Pay from your balance or retry."})
    holder: dict = {}

    def decide(open_loans):
        res = checkout_engine.evaluate(body.user_id, body.merchant_category, body.checkout_amount, open_loans, body.n_instalments)
        holder["res"] = res
        if not res["approved"]:
            return None, res
        if res["offer"]["kfs_sha256"] != body.kfs_sha256:
            holder["kfs_changed"] = res["offer"]["kfs_sha256"]
            return None, res
        return checkout_engine.new_loan_record(res, res["offer"], consent["consent_hash"], body.idempotency_key), res

    try:
        rec, res = db.sanction_consumer_loan(body.user_id, decide)
    except sqlite3.IntegrityError:  # the same idempotency key raced in: return the first loan
        prev = db.loan_by_idempotency_key(body.idempotency_key or "")
        if prev:
            return _sanctioned(prev, "REPLAY", True)
        raise
    subject = mask_upi(PERSONAS[body.user_id]["upi"])
    if rec is None and holder.get("kfs_changed"):
        raise HTTPException(status_code=409, detail={"code": "KFS_CHANGED", "message": "The terms changed since you viewed the "
                                                     "KFS. Please review the updated KFS.", "kfs_sha256": holder["kfs_changed"]})
    if rec is None:
        db.append_audit("CHECKOUT_CREDIT", subject, model_version=res["model_version"], decision=f"ACCEPT_{res['decision']}",
                        consent_hash=consent["consent_hash"], reason_codes=res["reasons"] or [res["message"] or ""],
                        details={"amount": body.checkout_amount, "category": body.merchant_category})
        raise HTTPException(status_code=409, detail={
            "code": res["decision"], "message": res["message"] or "Not approved: " + "; ".join(res["reasons"]),
            "reasons": res["reasons"], "counter_offer": res["counter_offer"]})
    did = db.append_audit("CHECKOUT_CREDIT_SANCTIONED", subject, model_version=res["model_version"], decision="LOAN_SANCTIONED",
                          consent_hash=consent["consent_hash"],
                          reason_codes=["KFS acknowledged", "Cooling-off acknowledged", f"Lender: {checkout_engine.LENDER}"],
                          details={"loan_id": rec["loan_id"], "principal": rec["principal_inr"], "fee": rec["fee_inr"],
                                   "apr_pct": rec["apr_pct"], "n_instalments": rec["n_instalments"], "kfs_sha256": body.kfs_sha256,
                                   "mandate": "UPI-Autopay REGISTERED (simulated)", "cic_reporting": "lender reports monthly"})
    out = _sanctioned(rec, did, False)
    out["mandate"] = {"type": "UPI-Autopay", "status": "REGISTERED (simulated)",
                      "max_debit_inr": max((i["amount"] for i in rec["schedule"][1:]), default=0.0),
                      "debit_dates": [i["due"] for i in rec["schedule"][1:]]}
    out["cic_reporting"] = "Reported to the credit bureaus monthly by the lender"
    out["kfs_sha256"] = body.kfs_sha256
    return out


@app.post("/api/checkout/reset")
def checkout_reset(body: CheckoutReset, user: Optional[dict] = Depends(current_user)):
    """Demo reset of the user's checkout loans. Destructive, so it is gated: two different RISK_OFFICERs
    (maker-checker), or the consumer itself when the server runs with PULSE_DEMO_MODE=1 and consent is active."""
    demo = os.environ.get("PULSE_DEMO_MODE") == "1"
    if not user:
        raise HTTPException(status_code=401, detail="Login required")
    approvals = {}
    if user["role"] == "RISK_OFFICER":
        r = _four_eyes("CHECKOUT_RESET", body.user_id, user, body.approval_id)
        if not r["execute"]:
            return r
        approvals = {"requested_by": r["requested_by"], "approved_by": r["approved_by"]}
    else:
        check_owner(user, body.user_id, allow_staff=False)
        if not demo:
            raise HTTPException(status_code=403, detail="RBAC: checkout reset needs two RISK_OFFICERs (or PULSE_DEMO_MODE=1 for the consumer)")
        require_consent(body.user_id)
    n = db.reset_consumer_loans(body.user_id)
    db.append_audit("CHECKOUT_DEMO_RESET", mask_upi(PERSONAS[body.user_id]["upi"]), decision="LOANS_REMOVED",
                    details={"loans_removed": n, "by": user["sub"], "demo_mode": demo, **approvals})
    return {"user_id": body.user_id, "loans_removed": n}


@app.post("/api/economics/simulate")
def economics(body: EconomicsRequest):
    p = body.model_dump()
    scenario = p.pop("scenario")
    return unit_economics.simulate(p, get_scorecard().pd_at, scenario)


@app.get("/api/economics/defaults")
def economics_defaults():
    """Defaults sourced from the live demo book (F3–F6): ticket = mean approved limit, tenure = mean expected Flex
    tenure at the priced lender, APR / fee = mean priced lender terms."""
    rows = []
    for mid in ("kirana_ramesh", "electronics_priya"):
        uw = _underwrite(mid)
        offers = kfs_engine.offer_menu(uw["score"]["score"], uw["limit"], apr_for(uw["score"]["score"]),
                                       uw["features"]["cashflow_volatility_index"], uw["fraud"]["is_fraud_flagged"],
                                       plan_for=_plan_fn(mid))
        o = next(x for x in offers if x["eligible"] and "Lowest all-in APR" in x["badges"])
        rows.append((uw["limit"], o["tenure_days"], o["apr_pct"], o["processing_fee_pct"] * 1.18))
    n = len(rows)
    return {"avg_loan_ticket_inr": round(sum(r[0] for r in rows) / n), "tenure_days": round(sum(r[1] for r in rows) / n),
            "apr_pct": round(sum(r[2] for r in rows) / n, 2), "lender_fee_pct": round(sum(r[3] for r in rows) / n, 2),
            "source": "mean of the demo book (Ramesh, Priya) at their priced lenders"}


@app.get("/api/risk/fraud-graph")
def risk_fraud_graph(merchant_id: MerchantId, role: str = Depends(require_role("RISK_OFFICER"))):
    require_consent(merchant_id)
    return analyze_fraud(merchant_id)


def _fit_fn(mid: str, uw: dict):
    """Bridge pricing: the cheapest eligible lender whose simple rate (= the all-in APR, the bridge has no fee) is within
    the cap. The amount is never changed here."""
    offers = [o for o in kfs_engine.offer_menu(uw["score"]["score"], uw["limit"], apr_for(uw["score"]["score"]),
                                               uw["features"]["cashflow_volatility_index"], uw["fraud"]["is_fraud_flagged"],
                                               plan_for=_plan_fn(mid), under_review=bool(uw["fraud"].get("refer_for_review")))
              if o["eligible"]]

    def fit(amount: int):
        ok = [o for o in offers if o["apr_pct"] <= kfs_engine.APR_CAP_ALL_IN and amount <= o["principal"]]
        o = min(ok, key=lambda o: o["apr_pct"]) if ok else None
        return {"lender_id": o["lender_id"], "lender_name": o["lender_name"], "apr_pct": o["apr_pct"]} if o else None
    return fit


def _window_repaid_fn(fc: dict, hist: list[float]):
    """Expected Flex deductions within the bridge window, from the forecast's expected sales (beyond the 14-day
    horizon: the historical daily average)."""
    pts = [f["forecast"] for f in fc.get("forecast", [])]
    avg = sum(hist) / len(hist) if hist else 0.0

    def repaid(days: int, pct: float) -> float:
        sales = [pts[i] if i < len(pts) else avg for i in range(days)]
        return sum(min(flex_edi_engine.DEFAULT_CAP, x * pct / 100) for x in sales)
    return repaid


def _offer_plan(mid: str, uw: dict, sim: dict, fc: dict | None = None) -> dict:
    from data_generator import now_utc
    hour_ist = (now_utc() + timedelta(hours=5, minutes=30)).hour
    s = _settlements(mid)
    apr = sim["inputs"]["apr_pct"]
    return forecast_engine.offer_plan(fc or forecast_14d(mid), uw["limit"], sim["inputs"]["flex_pct"],
                                      sum(s) / len(s) if s else 0.0, db.active_sanction(mid) is not None,
                                      db.nudge_consent_status(mid)["granted"], db.last_nudge(mid), hour_ist,
                                      repay_days_fn=lambda amt, pct: flex_edi_engine.plan(s, amt, apr, pct)["expected_days"],
                                      apr_pct=apr, fit_fn=_fit_fn(mid, uw), last_bridge_at=db.last_bridge(mid),
                                      window_repaid_fn=_window_repaid_fn(fc or forecast_14d(mid), s))


class NudgeConsent(Strict):
    subject_id: MerchantId
    action: Literal["grant", "revoke"]


@app.post("/api/consent/nudge")
def nudge_consent(body: NudgeConsent, user: Optional[dict] = Depends(current_user)):
    check_owner(user, body.subject_id, allow_staff=False)
    return db.set_nudge_consent(body.subject_id, body.action == "grant")


@app.get("/api/consent/nudge/{subject_id}")
def nudge_consent_get(subject_id: MerchantId, user: Optional[dict] = Depends(current_user)):
    check_owner(user, subject_id)
    return db.nudge_consent_status(subject_id)


@app.get("/api/merchant/{merchant_id}/forecast")
def merchant_forecast(merchant_id: MerchantId, opening_cash: Optional[float] = Query(None, ge=0, le=10_000_000),
                      user: Optional[dict] = Depends(current_user)):
    """Recompute the crunch and the offer with the merchant's own bank balance (or an Account Aggregator balance)."""
    check_owner(user, merchant_id)
    require_consent(merchant_id)
    daily = daily_settlements(merchant_id)
    import pandas as pd
    s = pd.Series(daily.values, index=pd.to_datetime(daily.index))
    fc = forecast_engine.forecast_from(s, get_transactions(merchant_id), PERSONAS[merchant_id]["upi"], opening_cash=opening_cash)
    uw = _underwrite(merchant_id)
    offers = kfs_engine.offer_menu(uw["score"]["score"], uw["limit"], apr_for(uw["score"]["score"]),
                                   uw["features"]["cashflow_volatility_index"], uw["fraud"]["is_fraud_flagged"],
                                   plan_for=_plan_fn(merchant_id), under_review=bool(uw["fraud"].get("refer_for_review")))
    priced = next((o for o in offers if o["eligible"] and "Lowest all-in APR" in o["badges"]), None)
    sim = _flex(merchant_id, uw, principal=priced["principal"], apr=priced["apr_pct"]) if priced else _flex(merchant_id, uw)
    return {"forecast": fc, "proactive_offer": _offer_plan(merchant_id, uw, sim, fc)}


class NudgeOutcome(Strict):
    taken_up: Optional[bool] = None
    crunch_happened: Optional[bool] = None


@app.post("/api/risk/nudges/{nudge_id}/outcome")
def nudge_outcome(nudge_id: int, body: NudgeOutcome, role: str = Depends(require_role("RISK_OFFICER"))):
    try:
        return db.record_nudge_outcome(nudge_id, body.taken_up, body.crunch_happened)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown nudge {nudge_id}")


@app.get("/api/risk/nudges")
def nudges_report(role: str = Depends(require_role("RISK_OFFICER"))):
    return db.nudge_report()


@app.get("/api/forecast/{merchant_id}/backtest")
def forecast_backtest(merchant_id: MerchantId, role: str = Depends(require_role("RISK_OFFICER"))):
    require_consent(merchant_id)
    f = forecast_14d(merchant_id)
    return {"merchant_id": merchant_id, "backtest": f["backtest"], "method": f["method"],
            "festivals_in_horizon": f["festivals_in_horizon"], "festival_uplift": f.get("festival_uplift")}


@app.post("/api/merchant/{merchant_id}/nudge/schedule")
def nudge_schedule(merchant_id: MerchantId, role: str = Depends(require_role("RISK_OFFICER"))):
    """The daily offer job (run by ops): applies every suppression rule, then schedules at most one nudge per crunch."""
    require_consent(merchant_id)
    uw = _underwrite(merchant_id)
    plan = _offer_plan(merchant_id, uw, _flex(merchant_id, uw))
    created = False
    d = plan["delivery"]
    if plan["show_offer"] and d and d["channels"]:
        created = db.schedule_nudge(merchant_id, forecast_14d(merchant_id)["crunch_start"], d["scheduled_at"], d["channels"],
                                    plan["offer"]["amount_inr"])
        if created:
            db.append_audit("NUDGE_SCHEDULED", mask_upi(PERSONAS[merchant_id]["upi"]), decision="NUDGE",
                            reason_codes=[plan["offer"]["headline"]],
                            details={"send_on": d["scheduled_at"], "channels": d["channels"], "amount": plan["offer"]["amount_inr"]})
    return {**plan, "scheduled": created}


@app.get("/api/risk/review-queue")
def risk_review_queue(limit: int = 50, role: str = Depends(require_role("RISK_OFFICER"))):
    cases = db.list_reviews(max(1, min(limit, 200)))
    return {"sla_working_days": db.REVIEW_SLA_WORKING_DAYS, "stats": db.review_stats(), "open": sum(c["status"] == "OPEN" for c in cases),
            "sla_breached_open": sum(c["status"] == "OPEN" and c["sla_breached"] for c in cases), "cases": cases}


class ReviewResolve(Strict):
    outcome: Literal["CLEAR", "DECLINE"]
    note: str = Field(..., min_length=10, max_length=500)
    approval_id: Optional[int] = Field(None, ge=1)


FOUR_EYES_CLEAR_ABOVE_INR = 100_000


@app.post("/api/risk/review-queue/{case_id}/resolve")
def risk_review_resolve(case_id: int, body: ReviewResolve, user: dict = Depends(require_staff)):
    """The reviewer is the token's subject. CLEAR of a merchant whose policy exposure exceeds ₹1 lakh needs a second,
    different RISK_OFFICER (maker-checker)."""
    case = next((c for c in db.list_reviews(500) if c["id"] == case_id), None)
    if case is None:
        raise HTTPException(status_code=404, detail=f"Unknown review case {case_id}")
    approvals = {}
    if body.outcome == "CLEAR":
        from scorecard_ml import limit_for
        f = compute_features(case["merchant_id"])
        exposure = limit_for(get_scorecard().evaluate(f, analyze_fraud(case["merchant_id"]))["score"], f["monthly_gmv"], False)
        if exposure > FOUR_EYES_CLEAR_ABOVE_INR:
            r = _four_eyes("FRAUD_CLEAR", f"case:{case_id}", user, body.approval_id)
            if not r["execute"]:
                return {**r, "exposure_inr": exposure}
            approvals = {"requested_by": r["requested_by"], "approved_by": r["approved_by"]}
    try:
        res = db.resolve_review(case_id, body.outcome, body.note, user["sub"])
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown review case {case_id}")
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    db.append_audit("FRAUD_REVIEW_RESOLVED", res["subject"], model_version="review-queue-v1", decision=body.outcome,
                    reason_codes=[body.note], details={"case_id": case_id, "reviewer": user["sub"], **approvals})
    return res


def _ladder(merchant_id: str, what_if: dict | None = None) -> dict:
    uw = _underwrite(merchant_id)
    hist = _settlements(merchant_id)
    last30, prev30 = sum(hist[-30:]), sum(hist[-60:-30])
    growth = (last30 / prev30 - 1) * 100 if prev30 else 0.0
    avg90_monthly = sum(hist) / len(hist) * 30 if hist else 0.0
    active30 = sum(1 for v in hist[-30:] if v > 0)
    fc = forecast_14d(merchant_id)
    apr = uw["apr"] or apr_for(uw["score"]["score"])
    stressed = [v * 0.8 for v in hist]
    cfo = {**main_econ_defaults(), **unit_economics.CFO_PLAN, "band_mix": unit_economics.DEFAULT_BAND_MIX}

    def afford_ok(amt: float) -> bool:
        return not flex_edi_engine.plan(stressed, amt, apr, flex_edi_engine.FLEX_MAX)["hits_max_tenure"]

    def econ_ok(amt: float) -> bool:  # gate on the F8 CFO plan (PD ×3, LGD 70%, no Flex credit), not the base case
        return unit_economics.model({**cfo, "avg_loan_ticket_inr": amt}, get_scorecard().pd_at)["an"]["net"] >= 0

    sanction = db.active_sanction(merchant_id)
    flex_pct = _flex(merchant_id, uw)["inputs"]["flex_pct"] if uw["limit"] > 0 else None
    weeks = ladder_engine.weeks_from_ledger(db.list_collections(merchant_id), flex_pct)
    score = uw["score"]["score"]
    if what_if:  # WHAT-IF only: same engine, hypothetical sales / score; never changes the real offer
        avg90_monthly = last30 = float(what_if["monthly_sales"])
        score = int(what_if["score"])
    out = ladder_engine.ladder(uw["limit"], uw["decision"], score, avg90_monthly, last30,
                               weeks, growth, uw["features"]["cashflow_volatility_index"] > 0.6, active30,
                               bool(fc.get("crunch_detected")) and not what_if, bool(uw["fraud"].get("refer_for_review")),
                               bool(uw["bureau"].get("dpd90_last_12m")), afford_ok, econ_ok,
                               diversion_confirmed=db.demo_flag(merchant_id, "diversion_confirmed"))
    out["signals"] = {"gmv_growth_pct": round(growth, 1), "soundbox_active_last_30": active30,
                      "flex_pct_for_due": flex_pct, "what_if": bool(what_if),
                      "active_loan": bool(sanction),
                      "repayment_source": "Flex collections ledger (F3); due = flex_step on each day's actual sales"}
    return out


def main_econ_defaults() -> dict:
    p = EconomicsRequest().model_dump()
    p.pop("scenario")
    return p


@app.get("/api/merchant/{merchant_id}/ladder")
def merchant_ladder(merchant_id: MerchantId, user: Optional[dict] = Depends(current_user)):
    check_owner(user, merchant_id)
    require_consent(merchant_id)
    return _ladder(merchant_id)


@app.get("/api/merchant/{merchant_id}/ladder/what-if")
def merchant_ladder_what_if(merchant_id: MerchantId, monthly_sales: float = Query(..., ge=0, le=50_000_000),
                            score: int = Query(..., ge=300, le=900), user: Optional[dict] = Depends(current_user)):
    """WHAT-IF: the same ladder engine with hypothetical monthly sales and score (no crunch assumed). Illustrative only:
    the real limit and offers are unchanged."""
    check_owner(user, merchant_id)
    require_consent(merchant_id)
    out = _ladder(merchant_id, {"monthly_sales": monthly_sales, "score": score})
    out["label"] = "WHAT-IF (illustrative): your actual limit and offers are unchanged"
    return out


@app.get("/api/risk/ladder-policy")
def ladder_policy(user: dict = Depends(require_staff)):
    return {"rungs": ladder_engine.policy_table(), "caps": ladder_engine.ladder.__doc__ or "",
            "rules": ladder_engine.__doc__}


class DemoReviewToggle(Strict):
    merchant_id: MerchantId
    on: bool


@app.post("/api/risk/demo/force-review")
def demo_force_review(body: DemoReviewToggle, user: dict = Depends(require_staff)):
    """DEMO ONLY (disabled in production): send a merchant to the fraud review queue to show the under-review card."""
    if os.environ.get("PULSE_ENV", "demo").lower() == "production":
        raise HTTPException(status_code=404, detail="Not available in production")
    db.set_demo_flag(body.merchant_id, "force_review", body.on)
    db.append_audit("DEMO_FORCE_REVIEW", mask_upi(PERSONAS[body.merchant_id]["upi"]), decision="ON" if body.on else "OFF",
                    details={"by": user["sub"]})
    return {"merchant_id": body.merchant_id, "force_review": body.on}


@app.get("/api/risk/model-card")
def model_card(user: dict = Depends(require_staff)):
    return get_scorecard().model_card()


@app.get("/api/risk/audit-logs")
def risk_audit(limit: int = 60, role: str = Depends(require_role("RISK_OFFICER"))):
    limit = max(1, min(limit, 500))
    return {"chain": db.verify_chain(), "logs": db.list_audit(limit), "consents": db.list_consents(30)}


@app.post("/api/risk/audit/checkpoint")
def audit_checkpoint(user: dict = Depends(require_staff)):
    """Sign the chain head (HMAC, KMS key in production) and append it to the WORM export file."""
    cp = db.write_checkpoint()
    return {**cp, "export": str(db.CHECKPOINT_PATH.name), "storage": db.CHECKPOINT_STORAGE}


@app.get("/api/risk/audit/verify")
def audit_verify(user: dict = Depends(require_staff)):
    return db.verify_against_checkpoint()


@app.post("/api/risk/retention/purge")
def retention_purge(user: dict = Depends(require_staff)):
    return {"purged": db.retention_purge(), "policy_days": db.RETENTION_DAYS,
            "data_localisation": "All personal data is stored and processed in India (cloud region ap-south-1 in production)."}


class Correction(Strict):
    field: Literal["name", "business", "city"]
    value: str = Field(..., min_length=2, max_length=80, pattern=r"^[\w .,&'()-]+$")


@app.get("/api/me/data")
def me_data(user: dict = Depends(require_user)):
    """DPDP right of access: everything we hold about the caller (the data principal)."""
    sid = user.get("merchant_id")
    if not sid:
        raise HTTPException(status_code=400, detail="Staff accounts have no personal data record here")
    if sid not in PERSONAS:  # self-serve account that has not linked a business yet
        acct = db.user_get(sid)
        return {"subject_id": sid, "account": _account_view(acct) if acct else None, "erased": db.is_erased(sid)}
    p = PERSONAS[sid]
    return {"subject_id": sid, "profile": {**masked_profile(p), **db.corrections(sid)}, "erased": db.is_erased(sid),
            **db.export_subject(sid, mask_upi(p["upi"]))}


@app.post("/api/me/correct")
def me_correct(body: Correction, user: dict = Depends(require_user)):
    sid = user.get("merchant_id")
    if not sid:
        raise HTTPException(status_code=400, detail="Staff accounts cannot correct a principal's data")
    return {"subject_id": sid, "corrections": db.add_correction(sid, body.field, body.value)}


@app.post("/api/me/erase")
def me_erase(user: dict = Depends(require_user)):
    """DPDP right to erasure. Underwriting consent is revoked first; audit rows stay pseudonymised (legal hold)."""
    sid = user.get("merchant_id")
    if not sid:
        raise HTTPException(status_code=400, detail="Staff accounts have no personal data record here")
    if db.active_sanction(sid):
        raise HTTPException(status_code=409, detail="An active loan must be closed before erasure (RBI record-keeping)")
    db.record_consent(sid, "revoke", actor=user["sub"])
    return {"subject_id": sid, "erased": db.erase_subject(sid),
            "retained": "Hash-chained audit rows (masked handles only) under a legal-retention hold"}


@app.exception_handler(KeyError)
async def key_error(_: Request, exc: KeyError):
    return JSONResponse({"detail": f"Unknown id {exc}"}, status_code=404)
