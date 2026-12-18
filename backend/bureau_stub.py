"""Plug-in stubs for bureau (CIC), KYC/PEP and Account Aggregator inputs.

In the demo NONE of these sources is connected: each returns `available: False` with neutral values, and the reason
codes say "not available in demo". The rules that consume them are real and tested with injected values.
Production: CIC pull (CIBIL/Experian/CRIF/Equifax) via the lender, CKYC + video-KYC + PEP/sanctions screening,
AA (Sahamati) bank-statement fetch under a separate consent.
"""
from __future__ import annotations

from typing import Any


def bureau_pull(subject_id: str, override: dict | None = None) -> dict[str, Any]:
    base = {"available": False, "source": "stub: bureau not connected in demo", "existing_emi_inr": 0.0,
            "active_loans": 0, "dpd90_last_12m": False, "written_off": False}
    return {**base, **(override or {})}


def kyc_check(subject_id: str, override: dict | None = None) -> dict[str, Any]:
    base = {"available": False, "source": "stub: CKYC / video-KYC / PEP screening not connected in demo",
            "status": "ASSUMED_OK", "pep": False, "sanctions_hit": False}
    return {**base, **(override or {})}


def aa_statement(subject_id: str) -> dict[str, Any]:
    return {"available": False, "source": "stub: Account Aggregator (Sahamati) fetch not connected in demo",
            "avg_bank_balance_inr": None}


def reason_lines(bureau: dict, kyc: dict) -> list[str]:
    out = []
    out.append("Bureau (CIC): " + ("checked" if bureau["available"] else "not available in demo (stub)"))
    out.append("KYC / PEP: " + ("checked" if kyc["available"] else "not available in demo (stub)"))
    return out
