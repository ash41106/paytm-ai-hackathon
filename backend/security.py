"""PII masking, tokenization, RBAC, the consent gate, rate limiting and security headers."""
from __future__ import annotations

import base64
import logging
import secrets
import hashlib
import hmac
import json
import os
import re
import time
from collections import defaultdict, deque
from typing import Callable

from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

_EPHEMERAL: dict[str, bytes] = {}


def _ephemeral(name: str) -> bytes:
    """Demo mode without the env var: a RANDOM per-process secret (never a constant from the source), with a warning.
    Effect: tokens and pseudonymous ids do not survive a restart (the UI silently logs in again); set the env var to
    keep them stable."""
    if name not in _EPHEMERAL:
        _EPHEMERAL[name] = secrets.token_bytes(32)
        logging.getLogger("pulsecredit.security").warning("%s not set: using a random per-process secret (demo mode)", name)
    return _EPHEMERAL[name]


def _token_salt() -> bytes:
    """HMAC salt for pseudonymous ids. Fails closed in production (PULSE_ENV=production): the salt must come from a
    KMS/secret store via PULSE_TOKEN_SALT. The demo fallback is only allowed outside production."""
    salt = os.environ.get("PULSE_TOKEN_SALT")
    if salt:
        return salt.encode()
    if os.environ.get("PULSE_ENV", "demo").lower() == "production":
        raise RuntimeError("PULSE_TOKEN_SALT must be set (from the KMS) when PULSE_ENV=production")
    return _ephemeral("PULSE_TOKEN_SALT")


TOKEN_SALT = _token_salt()



# ---------- PII masking & tokenization ----------
def mask_upi(upi: str) -> str:
    """ramesh.kirana@paytm -> ra***na@paytm"""
    if "@" not in upi:
        return upi
    local, psp = upi.split("@", 1)
    if len(local) <= 4:
        return f"{local[:1]}***@{psp}"
    return f"{local[:2]}***{local[-2:]}@{psp}"


def mask_pan(pan: str) -> str:
    """ABCDE1234F -> AB***34F"""
    return f"{pan[:2]}***{pan[-3:]}" if len(pan) >= 6 else "***"


def mask_mobile(mobile: str) -> str:
    """+919876543210 -> +91 98***43210"""
    digits = re.sub(r"\D", "", mobile)[-10:]
    return f"+91 {digits[:2]}***{digits[-5:]}" if len(digits) == 10 else "***"


def tokenize(value: str) -> str:
    """Keyed one-way token (HMAC-SHA256), stable across calls; does not reveal the raw handle."""
    return "tok_" + hmac.new(TOKEN_SALT, value.encode(), hashlib.sha256).hexdigest()[:12]


def masked_profile(p: dict) -> dict:
    out = dict(p)
    out["upi"] = mask_upi(p["upi"])
    out["pan"] = mask_pan(p["pan"]) if p.get("pan") else None
    out["mobile"] = mask_mobile(p["mobile"])
    out["subject_token"] = tokenize(p["upi"])
    return out


# ---------- Authentication (demo JWT, HS256) ----------
ROLES = {"MERCHANT", "CONSUMER", "RISK_OFFICER"}
TOKEN_TTL_S = 30 * 60


def _jwt_secret() -> bytes:
    """Signing key. Fails closed in production: PULSE_JWT_SECRET must come from the KMS/secret store."""
    s = os.environ.get("PULSE_JWT_SECRET")
    if s:
        return s.encode()
    if os.environ.get("PULSE_ENV", "demo").lower() == "production":
        raise RuntimeError("PULSE_JWT_SECRET must be set when PULSE_ENV=production")
    return _ephemeral("PULSE_JWT_SECRET")


JWT_SECRET = _jwt_secret()

# Demo identities (a production deployment uses the Paytm app session / OIDC instead; demo login is disabled there).
DEMO_PIN = "1234"
DEMO_USERS: dict[str, dict] = {
    "kirana_ramesh": {"role": "MERCHANT", "merchant_id": "kirana_ramesh"},
    "electronics_priya": {"role": "MERCHANT", "merchant_id": "electronics_priya"},
    "fraud_vikram": {"role": "MERCHANT", "merchant_id": "fraud_vikram"},
    "consumer_arjun": {"role": "CONSUMER", "merchant_id": "consumer_arjun"},
    "risk.officer.1": {"role": "RISK_OFFICER", "merchant_id": None},
    "risk.officer.2": {"role": "RISK_OFFICER", "merchant_id": None},
}


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def issue_token(sub: str, role: str, merchant_id: str | None, ttl: int = TOKEN_TTL_S) -> str:
    now = int(time.time())
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"sub": sub, "role": role, "merchant_id": merchant_id, "iat": now, "exp": now + ttl,
                            "iss": "pulsecredit-demo"}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(JWT_SECRET, f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


def decode_token(token: str) -> dict | None:
    """Verified claims, or None (bad signature, wrong alg, expired, malformed)."""
    try:
        head, body, sig = token.split(".")
        if json.loads(_unb64(head)).get("alg") != "HS256":
            return None
        want = _b64(hmac.new(JWT_SECRET, f"{head}.{body}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(want, sig):
            return None
        claims = json.loads(_unb64(body))
        if claims.get("exp", 0) < time.time() or claims.get("role") not in ROLES:
            return None
        return claims
    except Exception:
        return None


def current_user(authorization: str | None = Header(default=None)) -> dict | None:
    """The caller, from `Authorization: Bearer <jwt>`. Any X-Role header is ignored."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return decode_token(authorization.split(" ", 1)[1].strip())


def get_role(user: dict | None = Depends(current_user)) -> str:
    return user["role"] if user else "ANONYMOUS"


def require_user(user: dict | None = Depends(current_user)) -> dict:
    if not user:
        raise HTTPException(status_code=401, detail="Login required (Authorization: Bearer token)",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


def require_role(*allowed: str) -> Callable[..., str]:
    def dep(user: dict = Depends(require_user)) -> str:
        if user["role"] not in allowed:
            raise HTTPException(status_code=403, detail=f"RBAC: role {user['role']} cannot access this resource (requires {', '.join(allowed)})")
        return user["role"]
    return dep


def require_staff(user: dict = Depends(require_user)) -> dict:
    if user["role"] != "RISK_OFFICER":
        raise HTTPException(status_code=403, detail="RBAC: requires RISK_OFFICER")
    return user


def check_owner(user: dict | None, subject_id: str, allow_staff: bool = True) -> dict:
    """Object-level authorisation: a merchant/consumer token may act only on its own merchant_id (no IDOR)."""
    if not user:
        raise HTTPException(status_code=401, detail="Login required", headers={"WWW-Authenticate": "Bearer"})
    if user["role"] == "RISK_OFFICER" and allow_staff:
        return user
    if user.get("merchant_id") != subject_id:
        raise HTTPException(status_code=403, detail="Forbidden: this token may only access its own data")
    return user


# ---------- Consent gate ----------
def require_consent(subject_id: str) -> dict:
    from database import get_active_consent  # local import avoids a circular import
    c = get_active_consent(subject_id)
    if not c:
        raise HTTPException(status_code=403, detail={
            "code": "DPDP_CONSENT_MISSING",
            "message": "DPDP Act 2023: no active, purpose-bound consent for this data principal. Underwriting blocked.",
        })
    return c


# ---------- Middleware ----------
class RateLimitMiddleware(BaseHTTPMiddleware):
    """In-memory sliding-window limiter: `limit` requests per `window` seconds per client IP."""

    instances: list["RateLimitMiddleware"] = []  # lets the test-suite clear the window between tests

    def __init__(self, app, limit: int = 100, window: float = 60.0):
        super().__init__(app)
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)
        RateLimitMiddleware.instances.append(self)

    async def dispatch(self, request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        ip = request.client.host if request.client else "unknown"
        auth = request.headers.get("authorization", "")
        claims = decode_token(auth.split(" ", 1)[1]) if auth.lower().startswith("bearer ") else None
        key = f"{claims['sub'] if claims else 'anon'}|{ip}"  # per authenticated subject AND IP (shared store in prod)
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            retry = int(self.window - (now - q[0])) + 1
            return JSONResponse({"detail": "Rate limit exceeded (100 req/min)"}, status_code=429,
                                headers={"Retry-After": str(retry)})
        q.append(now)
        resp = await call_next(request)
        resp.headers["X-RateLimit-Limit"] = str(self.limit)
        resp.headers["X-RateLimit-Remaining"] = str(self.limit - len(q))
        return resp


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return resp
