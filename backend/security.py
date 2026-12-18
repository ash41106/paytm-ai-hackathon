"""PII masking, tokenization, RBAC, the consent gate, rate limiting and security headers."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from collections import defaultdict, deque
from typing import Callable

from fastapi import Header, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

def _token_salt() -> bytes:
    """HMAC salt for pseudonymous ids. Fails closed in production (PULSE_ENV=production): the salt must come from a
    KMS/secret store via PULSE_TOKEN_SALT. The demo fallback is only allowed outside production."""
    salt = os.environ.get("PULSE_TOKEN_SALT")
    if salt:
        return salt.encode()
    if os.environ.get("PULSE_ENV", "demo").lower() == "production":
        raise RuntimeError("PULSE_TOKEN_SALT must be set (from the KMS) when PULSE_ENV=production")
    return b"pulsecredit-demo-salt"


TOKEN_SALT = _token_salt()

ROLES = {"MERCHANT", "RISK_OFFICER"}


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
    out["pan"] = mask_pan(p["pan"])
    out["mobile"] = mask_mobile(p["mobile"])
    out["subject_token"] = tokenize(p["upi"])
    return out


# ---------- RBAC ----------
def get_role(x_role: str = Header(default="MERCHANT")) -> str:
    role = x_role.upper()
    if role not in ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid X-Role. Use one of {sorted(ROLES)}")
    return role


def require_role(*allowed: str) -> Callable[[str], str]:
    def dep(x_role: str = Header(default="MERCHANT")) -> str:
        role = get_role(x_role)
        if role not in allowed:
            raise HTTPException(status_code=403, detail=f"RBAC: role {role} cannot access this resource (requires {', '.join(allowed)})")
        return role
    return dep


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
        now = time.monotonic()
        q = self.hits[ip]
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
        return resp
