"""SQLite DPDP consent ledger and the hash-chained (tamper-evident) underwriting audit trail."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(os.environ.get("PULSE_DB_PATH") or Path(__file__).with_name("pulsecredit.db"))
_lock = threading.Lock()

PURPOSE_CODE = "CREDIT_UW_90D"
PURPOSE_TEXT = "Analyze 90-day Soundbox UPI cash flows for credit eligibility"
CONSENT_TTL_DAYS = 180
GENESIS = "0" * 64


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_db() -> None:
    with _lock, _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS consent_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id TEXT NOT NULL,
            purpose_code TEXT NOT NULL,
            purpose_text TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('GRANTED','REVOKED')),
            payload TEXT NOT NULL,
            consent_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT
        );
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            decision_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            subject TEXT NOT NULL,
            model_version TEXT,
            score INTEGER,
            decision TEXT,
            reason_codes TEXT,
            consent_hash TEXT,
            details TEXT,
            created_at TEXT NOT NULL,
            prev_hash TEXT NOT NULL,
            row_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS consumer_loans (
            loan_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            merchant_category TEXT NOT NULL,
            bill_amount_inr REAL NOT NULL,
            upfront_inr REAL NOT NULL,
            principal_inr REAL NOT NULL,
            fee_inr REAL NOT NULL,
            apr_pct REAL NOT NULL,
            monthly_emi_inr REAL NOT NULL,
            n_instalments INTEGER NOT NULL,
            schedule TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('ACTIVE','CLOSED','CANCELLED')),
            idempotency_key TEXT UNIQUE,
            consent_hash TEXT,
            created_at TEXT NOT NULL,
            cooling_off_ends TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS review_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            merchant_id TEXT NOT NULL,
            subject TEXT NOT NULL,
            model_version TEXT NOT NULL,
            score REAL NOT NULL,
            reason_codes TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('OPEN','CLEARED','BLOCKED')),
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_review_open ON review_queue(merchant_id) WHERE status = 'OPEN';
        CREATE TABLE IF NOT EXISTS review_outcomes (
            case_id INTEGER PRIMARY KEY REFERENCES review_queue(id),
            merchant_id TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK (outcome IN ('CLEAR','DECLINE')),
            note TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            case_score REAL NOT NULL,
            model_version TEXT NOT NULL,
            resolved_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS merchant_sanctions (
            sanction_id TEXT PRIMARY KEY,
            merchant_id TEXT NOT NULL,
            lender_id TEXT NOT NULL,
            kfs_id TEXT NOT NULL,
            kfs_sha256 TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('ACTIVE','CANCELLED')),
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_sanction_active ON merchant_sanctions(merchant_id) WHERE status = 'ACTIVE';
        CREATE TABLE IF NOT EXISTS nudge_consent (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id TEXT NOT NULL,
            purpose_code TEXT NOT NULL DEFAULT 'CREDIT_OFFER_NUDGE',
            status TEXT NOT NULL CHECK (status IN ('GRANTED','REVOKED')),
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS nudges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            merchant_id TEXT NOT NULL,
            crunch_start TEXT NOT NULL,
            send_on TEXT NOT NULL,
            channels TEXT NOT NULL,
            amount_inr REAL NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (merchant_id, crunch_start)
        );
        CREATE TABLE IF NOT EXISTS nudge_outcomes (
            nudge_id INTEGER PRIMARY KEY REFERENCES nudges(id),
            taken_up INTEGER,
            crunch_happened INTEGER,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS approvals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            target TEXT NOT NULL,
            requested_by TEXT NOT NULL,
            approved_by TEXT,
            status TEXT NOT NULL CHECK (status IN ('PENDING','APPROVED')),
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS profile_corrections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id TEXT NOT NULL,
            field TEXT NOT NULL,
            value TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS erasures (
            subject_id TEXT PRIMARY KEY,
            erased_at TEXT NOT NULL,
            note TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS login_attempts (
            username TEXT PRIMARY KEY,
            failures INTEGER NOT NULL DEFAULT 0,
            locked_until TEXT,
            last_audit_at TEXT,
            unaudited INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS demo_flags (
            merchant_id TEXT NOT NULL,
            flag TEXT NOT NULL,
            PRIMARY KEY (merchant_id, flag)
        );
        CREATE TABLE IF NOT EXISTS flex_collections (
            collection_id TEXT PRIMARY KEY,
            merchant_id TEXT NOT NULL,
            batch_date TEXT NOT NULL,
            sales_dates TEXT NOT NULL,
            net_settlement_inr REAL NOT NULL,
            deduction_inr REAL NOT NULL CHECK (deduction_inr >= 0),
            carried_forward_inr REAL NOT NULL,
            outstanding_inr REAL NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (merchant_id, batch_date)
        );
        CREATE TABLE IF NOT EXISTS app_users (
            user_id TEXT PRIMARY KEY,
            mobile TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            mpin_hash TEXT NOT NULL,
            mpin_salt TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'hi',
            business_json TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS otp_codes (
            mobile TEXT PRIMARY KEY,
            code_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            sent_count INTEGER NOT NULL DEFAULT 1,
            window_start TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_consumer_loans_user ON consumer_loans(user_id, status);
        -- the audit trail is append-only: block UPDATE and DELETE at the database level
        CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_logs
            BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_logs
            BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END;
        """)


def _now() -> datetime:
    from data_generator import now_utc  # pinned by PULSE_DEMO_DATE in demos (reproducible numbers)
    return now_utc()


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# ---------------- Consent ----------------
def record_consent(subject_id: str, action: str, notice_version: str = "v1.0", language: str = "en",
                   channel: str = "app", actor: str | None = None) -> dict[str, Any]:
    status = "GRANTED" if action == "grant" else "REVOKED"
    now = _now()
    expires = (now + timedelta(days=CONSENT_TTL_DAYS)).isoformat() if status == "GRANTED" else None
    payload = {
        "subject_id": subject_id, "purpose_code": PURPOSE_CODE, "purpose": PURPOSE_TEXT,
        "status": status, "timestamp": now.isoformat(), "expires_at": expires,
        "data_scope": ["soundbox_settlements_90d", "upi_inflows_90d", "upi_outflows_90d"],
        "nonce": uuid.uuid4().hex,
        # DPDP Rules 2025 consent artefact: which notice was shown, in which language, through which channel, by whom
        "notice_version": notice_version, "notice_language": language, "channel": channel, "actor": actor or subject_id,
        "consent_manager": "pulsecredit-cm-stub (a registered Consent Manager in production)",
    }
    payload_s = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    h = _sha(payload_s)
    with _lock, _conn() as c:
        c.execute("INSERT INTO consent_ledger(subject_id,purpose_code,purpose_text,status,payload,consent_hash,created_at,expires_at)"
                  " VALUES (?,?,?,?,?,?,?,?)",
                  (subject_id, PURPOSE_CODE, PURPOSE_TEXT, status, payload_s, h, now.isoformat(), expires))
    append_audit(f"CONSENT_{status}", subject_id, consent_hash=h,
                 details={"purpose_code": PURPOSE_CODE, "notice_version": notice_version, "language": language, "channel": channel})
    return consent_status(subject_id)


def get_active_consent(subject_id: str) -> dict[str, Any] | None:
    """The latest ledger row decides. It must be GRANTED, unexpired, and its hash must re-verify."""
    with _conn() as c:
        r = c.execute("SELECT * FROM consent_ledger WHERE subject_id=? AND purpose_code=? ORDER BY id DESC LIMIT 1",
                      (subject_id, PURPOSE_CODE)).fetchone()
    if not r or r["status"] != "GRANTED":
        return None
    if r["expires_at"] and datetime.fromisoformat(r["expires_at"]) < _now():
        return None
    if _sha(r["payload"]) != r["consent_hash"]:  # tampered ledger row
        return None
    return dict(r)


def consent_status(subject_id: str) -> dict[str, Any]:
    with _conn() as c:
        r = c.execute("SELECT * FROM consent_ledger WHERE subject_id=? ORDER BY id DESC LIMIT 1", (subject_id,)).fetchone()
    active = get_active_consent(subject_id)
    return {
        "subject_id": subject_id,
        "active": active is not None,
        "status": r["status"] if r else "NONE",
        "consent_hash": r["consent_hash"] if r else None,
        "purpose_code": PURPOSE_CODE,
        "purpose": PURPOSE_TEXT,
        "granted_at": r["created_at"] if r else None,
        "expires_at": r["expires_at"] if r else None,
        "hash_verified": bool(active) if r and r["status"] == "GRANTED" else None,
    }


def list_consents(limit: int = 50) -> list[dict[str, Any]]:
    with _conn() as c:
        rows = c.execute("SELECT id,subject_id,purpose_code,status,consent_hash,created_at,expires_at FROM consent_ledger ORDER BY id DESC LIMIT ?",
                         (limit,)).fetchall()
    return [dict(r) for r in rows]


# ---------------- Audit trail ----------------
def append_audit(event_type: str, subject: str, *, model_version: str | None = None, score: int | None = None,
                 decision: str | None = None, reason_codes: list[str] | None = None,
                 consent_hash: str | None = None, details: dict | None = None) -> str:
    decision_id = f"DEC-{_now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:10].upper()}"
    created = _now().isoformat()
    rc = json.dumps(reason_codes or [], ensure_ascii=False)
    det = json.dumps(details or {}, ensure_ascii=False, sort_keys=True)
    with _lock, _conn() as c:
        last = c.execute("SELECT row_hash FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()
        prev = last["row_hash"] if last else GENESIS
        body = "|".join([decision_id, event_type, subject, model_version or "", str(score if score is not None else ""),
                         decision or "", rc, consent_hash or "", det, created, prev])
        row_hash = _sha(body)
        c.execute("INSERT INTO audit_logs(decision_id,event_type,subject,model_version,score,decision,reason_codes,consent_hash,details,created_at,prev_hash,row_hash)"
                  " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (decision_id, event_type, subject, model_version, score, decision, rc, consent_hash, det, created, prev, row_hash))
    return decision_id


def recent_decision(event_type: str, subject: str, score: int | None, decision: str | None,
                    within_s: float | None = None) -> str | None:
    """decision_id of an identical event (same subject, score, decision) logged in the last `within_s` seconds,
    or since 00:00 UTC today when within_s is None."""
    since = (_now() - timedelta(seconds=within_s)).isoformat() if within_s else \
        _now().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    with _conn() as c:
        r = c.execute("SELECT decision_id FROM audit_logs WHERE event_type=? AND subject=? AND score IS ? AND decision IS ?"
                      " AND created_at >= ? ORDER BY id DESC LIMIT 1", (event_type, subject, score, decision, since)).fetchone()
    return r["decision_id"] if r else None


def verify_chain() -> dict[str, Any]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM audit_logs ORDER BY id ASC").fetchall()
    prev = GENESIS
    for r in rows:
        body = "|".join([r["decision_id"], r["event_type"], r["subject"], r["model_version"] or "",
                         str(r["score"] if r["score"] is not None else ""), r["decision"] or "", r["reason_codes"],
                         r["consent_hash"] or "", r["details"], r["created_at"], prev])
        if r["prev_hash"] != prev or _sha(body) != r["row_hash"]:
            return {"valid": False, "broken_at_id": r["id"], "rows": len(rows)}
        prev = r["row_hash"]
    return {"valid": True, "broken_at_id": None, "rows": len(rows), "head_hash": prev}


def list_audit(limit: int = 100) -> list[dict[str, Any]]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["reason_codes"] = json.loads(d["reason_codes"] or "[]")
        d["details"] = json.loads(d["details"] or "{}")
        out.append(d)
    return out


# ---------------- Consumer checkout-credit ledger (exposure tracking) ----------------
def _loan_row(r: sqlite3.Row) -> dict[str, Any]:
    d = dict(r)
    d["schedule"] = json.loads(d["schedule"])
    return d


def open_consumer_loans(user_id: str) -> list[dict[str, Any]]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM consumer_loans WHERE user_id=? AND status='ACTIVE' ORDER BY created_at",
                         (user_id,)).fetchall()
    return [_loan_row(r) for r in rows]


def loan_by_idempotency_key(key: str) -> dict[str, Any] | None:
    with _conn() as c:
        r = c.execute("SELECT * FROM consumer_loans WHERE idempotency_key=?", (key,)).fetchone()
    return _loan_row(r) if r else None


def sanction_consumer_loan(user_id: str, decide_fn) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Atomically re-decide against the CURRENT open loans and insert the loan if still approved.

    `decide_fn(open_loans) -> (loan_record | None, decision)`. The process lock plus BEGIN IMMEDIATE serialise
    concurrent accepts, so two requests can never both consume the same headroom on the credit line."""
    with _lock:
        c = _conn()
        c.isolation_level = None  # explicit transaction control
        try:
            c.execute("BEGIN IMMEDIATE")
            rows = c.execute("SELECT * FROM consumer_loans WHERE user_id=? AND status='ACTIVE' ORDER BY created_at",
                             (user_id,)).fetchall()
            rec, decision = decide_fn([_loan_row(r) for r in rows])
            if rec is not None:
                c.execute("INSERT INTO consumer_loans(loan_id,user_id,merchant_category,bill_amount_inr,upfront_inr,principal_inr,"
                          "fee_inr,apr_pct,monthly_emi_inr,n_instalments,schedule,status,idempotency_key,consent_hash,created_at,"
                          "cooling_off_ends) VALUES (?,?,?,?,?,?,?,?,?,?,?,'ACTIVE',?,?,?,?)",
                          (rec["loan_id"], user_id, rec["merchant_category"], rec["bill_amount_inr"], rec["upfront_inr"],
                           rec["principal_inr"], rec["fee_inr"], rec["apr_pct"], rec["monthly_emi_inr"], rec["n_instalments"],
                           json.dumps(rec["schedule"]), rec.get("idempotency_key"), rec.get("consent_hash"),
                           _now().isoformat(), rec["cooling_off_ends"]))
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise
        finally:
            c.close()
    return rec, decision


def reset_consumer_loans(user_id: str) -> int:
    """Demo reset: removes the user's checkout loans (the audit trail is untouched and records the reset)."""
    with _lock, _conn() as c:
        n = c.execute("DELETE FROM consumer_loans WHERE user_id=?", (user_id,)).rowcount
    return n


def record_collections(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Idempotent: one row per merchant per payout batch; a re-run (retry after a PA timeout) inserts nothing."""
    ins = 0
    with _lock, _conn() as c:
        for r in rows:
            cur = c.execute(
                "INSERT OR IGNORE INTO flex_collections (collection_id, merchant_id, batch_date, sales_dates, "
                "net_settlement_inr, deduction_inr, carried_forward_inr, outstanding_inr, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (r["collection_id"], r["merchant_id"], r["batch_date"], r["sales_dates"], r["net_settlement_inr"],
                 r["deduction_inr"], r["carried_forward_inr"], r["outstanding_inr"], _now().isoformat()))
            ins += cur.rowcount
    return {"inserted": ins, "duplicates_ignored": len(rows) - ins}


def reset_collections(merchant_id: str) -> int:
    with _lock, _conn() as c:
        return c.execute("DELETE FROM flex_collections WHERE merchant_id = ?", (merchant_id,)).rowcount


def enqueue_review(merchant_id: str, subject: str, model_version: str, score: float, reason_codes: list[str]) -> bool:
    """One OPEN review case per merchant (partial unique index); returns True if a new case was opened."""
    with _lock, _conn() as c:
        cur = c.execute("INSERT OR IGNORE INTO review_queue (merchant_id, subject, model_version, score, reason_codes, "
                        "status, created_at) VALUES (?,?,?,?,?,'OPEN',?)",
                        (merchant_id, subject, model_version, score, json.dumps(reason_codes), _now().isoformat()))
        return cur.rowcount == 1


REVIEW_SLA_WORKING_DAYS = 2


def review_due(created: datetime, working_days: int = REVIEW_SLA_WORKING_DAYS) -> datetime:
    """Deadline = created + N working days (Mon-Fri; bank holidays are a roadmap item)."""
    d, left = created, working_days
    while left > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            left -= 1
    return d


def list_reviews(limit: int = 50, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or _now()
    with _lock, _conn() as c:
        rows = c.execute("SELECT q.id, q.merchant_id, q.subject, q.model_version, q.score, q.reason_codes, q.status, "
                         "q.created_at, o.outcome, o.note, o.reviewer, o.resolved_at FROM review_queue q "
                         "LEFT JOIN review_outcomes o ON o.case_id = q.id ORDER BY q.id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        created = datetime.fromisoformat(r["created_at"])
        due = review_due(created)
        end = datetime.fromisoformat(r["resolved_at"]) if r["resolved_at"] else now
        out.append({**dict(r), "reason_codes": json.loads(r["reason_codes"]), "due_at": due.isoformat(),
                    "age_hours": round((end - created).total_seconds() / 3600, 1),
                    "sla_breached": end > due})
    return out


def resolve_review(case_id: int, outcome: str, note: str, reviewer: str) -> dict[str, Any]:
    """Close an OPEN case once; the outcome is stored (it is a training label for the fraud weights)."""
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM review_queue WHERE id = ?", (case_id,)).fetchone()
        if r is None:
            raise KeyError(f"review case {case_id}")
        if r["status"] != "OPEN":
            raise ValueError(f"case {case_id} is already {r['status']}")
        c.execute("UPDATE review_queue SET status = ? WHERE id = ?", ("CLEARED" if outcome == "CLEAR" else "BLOCKED", case_id))
        c.execute("INSERT INTO review_outcomes (case_id, merchant_id, outcome, note, reviewer, case_score, model_version, "
                  "resolved_at) VALUES (?,?,?,?,?,?,?,?)", (case_id, r["merchant_id"], outcome, note, reviewer,
                                                            r["score"], r["model_version"], _now().isoformat()))
        return {"case_id": case_id, "merchant_id": r["merchant_id"], "subject": r["subject"], "outcome": outcome}


def latest_review_outcome(merchant_id: str) -> dict[str, Any] | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM review_outcomes WHERE merchant_id = ? ORDER BY case_id DESC LIMIT 1",
                      (merchant_id,)).fetchone()
    return dict(r) if r else None


def active_sanction(merchant_id: str) -> dict[str, Any] | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT payload FROM merchant_sanctions WHERE merchant_id = ? AND status = 'ACTIVE'",
                      (merchant_id,)).fetchone()
    return json.loads(r["payload"]) if r else None


def create_sanction(merchant_id: str, lender_id: str, kfs_id: str, kfs_sha256: str, payload: dict[str, Any]) -> tuple[dict, bool]:
    """One ACTIVE sanction per merchant (partial unique index). Returns (record, created). A retry or a double click
    returns the existing sanction instead of creating a second loan."""
    with _lock, _conn() as c:
        cur = c.execute("INSERT OR IGNORE INTO merchant_sanctions (sanction_id, merchant_id, lender_id, kfs_id, kfs_sha256, "
                        "payload, status, created_at) VALUES (?,?,?,?,?,?,'ACTIVE',?)",
                        (payload["sanction_id"], merchant_id, lender_id, kfs_id, kfs_sha256, json.dumps(payload),
                         _now().isoformat()))
        if cur.rowcount == 1:
            return payload, True
        r = c.execute("SELECT payload FROM merchant_sanctions WHERE merchant_id = ? AND status = 'ACTIVE'",
                      (merchant_id,)).fetchone()
    return json.loads(r["payload"]), False


def cancel_sanctions(merchant_id: str) -> int:
    with _lock, _conn() as c:
        return c.execute("UPDATE merchant_sanctions SET status = 'CANCELLED' WHERE merchant_id = ? AND status = 'ACTIVE'",
                         (merchant_id,)).rowcount


NUDGE_PURPOSE = "CREDIT_OFFER_NUDGE"


def set_nudge_consent(subject_id: str, grant: bool) -> dict[str, Any]:
    """Marketing/nudge consent is SEPARATE from the underwriting consent (DPDP purpose limitation)."""
    with _lock, _conn() as c:
        c.execute("INSERT INTO nudge_consent (subject_id, purpose_code, status, created_at) VALUES (?,?,?,?)",
                  (subject_id, NUDGE_PURPOSE, "GRANTED" if grant else "REVOKED", _now().isoformat()))
    append_audit(f"NUDGE_CONSENT_{'GRANTED' if grant else 'REVOKED'}", subject_id, details={"purpose_code": NUDGE_PURPOSE})
    return nudge_consent_status(subject_id)


def nudge_consent_status(subject_id: str) -> dict[str, Any]:
    with _lock, _conn() as c:
        r = c.execute("SELECT status, created_at FROM nudge_consent WHERE subject_id = ? ORDER BY id DESC LIMIT 1",
                      (subject_id,)).fetchone()
    return {"subject_id": subject_id, "purpose_code": NUDGE_PURPOSE, "granted": bool(r and r["status"] == "GRANTED"),
            "updated_at": r["created_at"] if r else None}


def last_nudge(merchant_id: str) -> str | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT send_on FROM nudges WHERE merchant_id = ? ORDER BY send_on DESC LIMIT 1", (merchant_id,)).fetchone()
    return r["send_on"] if r else None


def schedule_nudge(merchant_id: str, crunch_start: str, send_on: str, channels: list[str], amount: float) -> bool:
    """Idempotent per merchant + crunch window."""
    with _lock, _conn() as c:
        cur = c.execute("INSERT OR IGNORE INTO nudges (merchant_id, crunch_start, send_on, channels, amount_inr, created_at) "
                        "VALUES (?,?,?,?,?,?)", (merchant_id, crunch_start, send_on, json.dumps(channels), amount, _now().isoformat()))
        return cur.rowcount == 1


def record_nudge_outcome(nudge_id: int, taken_up: bool | None = None, crunch_happened: bool | None = None) -> dict[str, Any]:
    """Outcome labels per nudge: did the merchant take the loan, and did the predicted crunch actually happen."""
    with _lock, _conn() as c:
        if c.execute("SELECT 1 FROM nudges WHERE id = ?", (nudge_id,)).fetchone() is None:
            raise KeyError(f"nudge {nudge_id}")
        cur = c.execute("SELECT taken_up, crunch_happened FROM nudge_outcomes WHERE nudge_id = ?", (nudge_id,)).fetchone()
        t = int(taken_up) if taken_up is not None else (cur["taken_up"] if cur else None)
        h = int(crunch_happened) if crunch_happened is not None else (cur["crunch_happened"] if cur else None)
        c.execute("INSERT OR REPLACE INTO nudge_outcomes (nudge_id, taken_up, crunch_happened, updated_at) VALUES (?,?,?,?)",
                  (nudge_id, t, h, _now().isoformat()))
    return {"nudge_id": nudge_id, "taken_up": t, "crunch_happened": h}


def mark_take_up(merchant_id: str, within_days: int = 14) -> int | None:
    """On a KFS accept, the latest nudge for the merchant in the last `within_days` counts as taken up."""
    with _lock, _conn() as c:
        r = c.execute("SELECT id, created_at FROM nudges WHERE merchant_id = ? ORDER BY id DESC LIMIT 1", (merchant_id,)).fetchone()
    if not r or (_now() - datetime.fromisoformat(r["created_at"])).days > within_days:
        return None
    record_nudge_outcome(r["id"], taken_up=True)
    return r["id"]


def nudge_report(limit: int = 100) -> dict[str, Any]:
    with _lock, _conn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT n.id, n.merchant_id, n.crunch_start, n.send_on, n.channels, n.amount_inr, o.taken_up, o.crunch_happened "
            "FROM nudges n LEFT JOIN nudge_outcomes o ON o.nudge_id = n.id ORDER BY n.id DESC LIMIT ?", (limit,)).fetchall()]
    judged = [r for r in rows if r["crunch_happened"] is not None]
    taken = [r for r in rows if r["taken_up"] is not None]
    return {"nudges": rows, "sent": len(rows),
            "take_up_rate": round(sum(r["taken_up"] for r in taken) / len(rows), 3) if rows else None,
            "crunch_precision": round(sum(r["crunch_happened"] for r in judged) / len(judged), 3) if judged else None,
            "judged": len(judged),
            "definition": "take-up = accepted a KFS within 14 days of the nudge; precision = share of judged nudges whose "
                          "predicted crunch actually happened (balance went below zero)."}


def last_bridge(merchant_id: str) -> str | None:
    """Date of the merchant's latest non-cancelled Bridge sanction (bridge frequency limit)."""
    with _lock, _conn() as c:
        rows = c.execute("SELECT payload, created_at FROM merchant_sanctions WHERE merchant_id = ? AND status != 'CANCELLED' "
                         "ORDER BY created_at DESC", (merchant_id,)).fetchall()
    for r in rows:
        if json.loads(r["payload"]).get("product") == "bridge":
            return r["created_at"]
    return None


# ---------------- maker-checker (4 eyes) ----------------
def four_eyes(action: str, target: str, user_sub: str, approval_id: int | None, payload: dict | None = None) -> dict[str, Any]:
    """First call opens a PENDING approval; a DIFFERENT staff member completes it with the approval_id.
    Returns {"execute": bool, ...}."""
    with _lock, _conn() as c:
        if approval_id is None:
            cur = c.execute("INSERT INTO approvals (action, target, requested_by, status, payload, created_at) "
                            "VALUES (?,?,?,?,?,?)", (action, target, user_sub, "PENDING", json.dumps(payload or {}), _now().isoformat()))
            return {"execute": False, "status": "PENDING_SECOND_APPROVAL", "approval_id": cur.lastrowid,
                    "requested_by": user_sub, "message": "A second, different RISK_OFFICER must approve this action."}
        r = c.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        if r is None or r["action"] != action or r["target"] != target:
            raise KeyError(f"approval {approval_id}")
        if r["status"] != "PENDING":
            raise ValueError("approval already used")
        if r["requested_by"] == user_sub:
            raise PermissionError("4-eyes: the approver must be a different person from the requester")
        c.execute("UPDATE approvals SET status = 'APPROVED', approved_by = ? WHERE id = ?", (user_sub, approval_id))
    return {"execute": True, "approval_id": approval_id, "requested_by": r["requested_by"], "approved_by": user_sub,
            "payload": json.loads(r["payload"])}


# ---------------- DPDP data-principal rights ----------------
CORRECTABLE_FIELDS = ("name", "business", "city")
RETENTION_DAYS = {"nudges": 180, "consent_revoked": 365 * 3, "nudge_consent": 365}


def add_correction(subject_id: str, field: str, value: str) -> dict[str, Any]:
    with _lock, _conn() as c:
        c.execute("INSERT INTO profile_corrections (subject_id, field, value, created_at) VALUES (?,?,?,?)",
                  (subject_id, field, value, _now().isoformat()))
    append_audit("DPDP_CORRECTION", subject_id, details={"field": field})
    return corrections(subject_id)


def corrections(subject_id: str) -> dict[str, str]:
    with _lock, _conn() as c:
        rows = c.execute("SELECT field, value FROM profile_corrections WHERE subject_id = ? ORDER BY id", (subject_id,)).fetchall()
    return {r["field"]: r["value"] for r in rows}


def is_erased(subject_id: str) -> bool:
    with _lock, _conn() as c:
        return c.execute("SELECT 1 FROM erasures WHERE subject_id = ?", (subject_id,)).fetchone() is not None


def export_subject(subject_id: str, masked_subject: str) -> dict[str, Any]:
    with _lock, _conn() as c:
        q = lambda sql, *a: [dict(r) for r in c.execute(sql, a).fetchall()]  # noqa: E731
        return {
            "consents": q("SELECT purpose_code, status, created_at, expires_at, payload FROM consent_ledger WHERE subject_id = ?", subject_id),
            "nudge_consents": q("SELECT purpose_code, status, created_at FROM nudge_consent WHERE subject_id = ?", subject_id),
            "loans": q("SELECT loan_id, principal_inr, status, created_at FROM consumer_loans WHERE user_id = ?", subject_id),
            "sanctions": q("SELECT sanction_id, lender_id, kfs_id, status, created_at FROM merchant_sanctions WHERE merchant_id = ?", subject_id),
            "nudges": q("SELECT id, send_on, channels, amount_inr FROM nudges WHERE merchant_id = ?", subject_id),
            "corrections": q("SELECT field, value, created_at FROM profile_corrections WHERE subject_id = ?", subject_id),
            "audit_events": q("SELECT event_type, decision, created_at FROM audit_logs WHERE subject IN (?, ?)", subject_id, masked_subject),
        }


def erase_subject(subject_id: str) -> dict[str, int]:
    """Erase personal data we hold for the principal. Hash-chained audit rows are KEPT (pseudonymised: masked
    handles only) under a legal-retention hold (RBI record-keeping); the consent ledger keeps hashes only."""
    with _lock, _conn() as c:
        n = {
            "nudges": c.execute("DELETE FROM nudges WHERE merchant_id = ?", (subject_id,)).rowcount,
            "nudge_consent": c.execute("DELETE FROM nudge_consent WHERE subject_id = ?", (subject_id,)).rowcount,
            "corrections": c.execute("DELETE FROM profile_corrections WHERE subject_id = ?", (subject_id,)).rowcount,
            "collections": c.execute("DELETE FROM flex_collections WHERE merchant_id = ?", (subject_id,)).rowcount,
            "consent_payloads_redacted": c.execute("UPDATE consent_ledger SET payload = '{\"redacted\":true}' WHERE subject_id = ?",
                                                   (subject_id,)).rowcount,
        }
        c.execute("INSERT OR REPLACE INTO erasures (subject_id, erased_at, note) VALUES (?,?,?)",
                  (subject_id, _now().isoformat(), "Audit rows retained pseudonymised under legal hold"))
    append_audit("DPDP_ERASURE", subject_id, decision="ERASED", details=n)
    return n


def retention_purge(now: datetime | None = None) -> dict[str, int]:
    now = now or _now()
    cut = lambda d: (now - timedelta(days=d)).isoformat()  # noqa: E731
    with _lock, _conn() as c:
        n = {
            "nudges": c.execute("DELETE FROM nudges WHERE created_at < ?", (cut(RETENTION_DAYS["nudges"]),)).rowcount,
            "nudge_consent": c.execute("DELETE FROM nudge_consent WHERE created_at < ?", (cut(RETENTION_DAYS["nudge_consent"]),)).rowcount,
            "consent_payloads_redacted": c.execute(
                "UPDATE consent_ledger SET payload = '{\"redacted\":true}' WHERE status = 'REVOKED' AND created_at < ?",
                (cut(RETENTION_DAYS["consent_revoked"]),)).rowcount,
        }
    append_audit("RETENTION_PURGE", "system", details=n)
    return n


# ---------------- audit checkpoints (WORM export stub) ----------------
# STUB: a local append-only file stands in for WORM storage. Production: an external sink the app's DB credentials
# cannot modify (S3 Object Lock in compliance mode, in a separate AWS account), written on a schedule.
CHECKPOINT_PATH = Path(os.environ.get("PULSE_CHECKPOINT_PATH") or DB_PATH.with_suffix(".checkpoints.WORM-STUB.jsonl"))
CHECKPOINT_STORAGE = ("STUB: local append-only file next to the DB (not tamper-proof against a host compromise). "
                      "Production: S3 Object Lock (compliance mode) in a separate account.")


def _audit_key() -> bytes:
    k = os.environ.get("PULSE_AUDIT_KEY")
    if k:
        return k.encode()
    if os.environ.get("PULSE_ENV", "demo").lower() == "production":
        raise RuntimeError("PULSE_AUDIT_KEY must be set (KMS) in production")
    from security import _ephemeral  # random per-process key in demo mode (checkpoints then verify only in-process)
    return _ephemeral("PULSE_AUDIT_KEY")


def write_checkpoint() -> dict[str, Any]:
    """Sign the current chain head (rows, head hash) with HMAC and append it to an append-only file
    (stands in for S3 Object Lock / WORM storage)."""
    v = verify_chain()
    body = {"rows": v["rows"], "head_hash": v.get("head_hash", GENESIS), "at": _now().isoformat(), "storage": "WORM-STUB"}
    body["hmac"] = hmac.new(_audit_key(), json.dumps({k: body[k] for k in ("rows", "head_hash", "at")}, sort_keys=True).encode(),
                            hashlib.sha256).hexdigest()
    with open(CHECKPOINT_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(body) + "\n")
    return body


def verify_against_checkpoint() -> dict[str, Any]:
    """The chain must verify AND the row at the last checkpoint's height must still carry the signed head hash.
    A full rewrite (recomputing every hash) passes verify_chain but fails here."""
    v = verify_chain()
    if not CHECKPOINT_PATH.exists():
        return {**v, "checkpoint": None, "anchored": False}
    lines = [l for l in CHECKPOINT_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    cp = json.loads(lines[-1])
    sig_ok = hmac.compare_digest(cp["hmac"], hmac.new(_audit_key(), json.dumps({k: cp[k] for k in ("rows", "head_hash", "at")},
                                                                               sort_keys=True).encode(), hashlib.sha256).hexdigest())
    with _conn() as c:
        r = c.execute("SELECT row_hash FROM audit_logs ORDER BY id ASC LIMIT 1 OFFSET ?", (max(cp["rows"] - 1, 0),)).fetchone()
    head_ok = (cp["rows"] == 0) or (r is not None and r["row_hash"] == cp["head_hash"])
    return {**v, "checkpoint": cp, "checkpoint_signature_valid": sig_ok, "anchored": bool(v["valid"] and sig_ok and head_ok),
            "storage": CHECKPOINT_STORAGE}


# ---------------- login throttling (per username + IP, progressive delay) ----------------
# An attacker can no longer lock a risk officer out: the throttle is keyed on username AND client IP, and it is a
# growing delay (2, 4, 8 … s, max 15 min) instead of a hard account lock.
THROTTLE_FREE_FAILURES, THROTTLE_MAX_S, FAILED_AUDIT_EVERY_S = 2, 900, 60
LOCKOUT_FAILURES, LOCKOUT_MINUTES = 5, 15  # kept for messages: 5+ failures already mean a ≥ 8 s delay, rising to 15 min


def _key(username: str, ip: str) -> str:
    return f"{username}|{ip}"


def login_locked_until(username: str, ip: str = "unknown") -> str | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT locked_until FROM login_attempts WHERE username = ?", (_key(username, ip),)).fetchone()
    if r and r["locked_until"] and datetime.fromisoformat(r["locked_until"]) > _now():
        return r["locked_until"]
    return None


def throttle_delay_s(failures: int) -> int:
    return 0 if failures <= THROTTLE_FREE_FAILURES else min(THROTTLE_MAX_S, 2 ** (failures - THROTTLE_FREE_FAILURES))


def login_failed(username: str, ip: str = "unknown") -> dict[str, Any]:
    """Count a failure for this username+IP and set the next allowed time (progressive delay). LOGIN_FAILED audit rows
    are coalesced (<= 1 per key per minute, carrying the count) so a brute-force run cannot flood the audit log."""
    now = _now()
    key = _key(username, ip)
    audit = None
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM login_attempts WHERE username = ?", (key,)).fetchone()
        fails = (r["failures"] if r else 0) + 1
        unaud = (r["unaudited"] if r else 0) + 1
        last = datetime.fromisoformat(r["last_audit_at"]) if r and r["last_audit_at"] else None
        delay = throttle_delay_s(fails)
        until = (now + timedelta(seconds=delay)).isoformat() if delay else None
        if last is None or (now - last).total_seconds() >= FAILED_AUDIT_EVERY_S or fails == LOCKOUT_FAILURES:
            audit = ("LOGIN_THROTTLED" if fails >= LOCKOUT_FAILURES else "LOGIN_FAILED",
                     {"coalesced_failures": unaud, "failures": fails, "delay_s": delay, "ip": ip})
        if audit:
            last_s, unaud = now.isoformat(), 0
        else:
            last_s = r["last_audit_at"] if r else None
        c.execute("INSERT OR REPLACE INTO login_attempts (username, failures, locked_until, last_audit_at, unaudited) "
                  "VALUES (?,?,?,?,?)", (key, fails, until, last_s, unaud))
    if audit:
        append_audit(audit[0], username, decision="DENY", details=audit[1])
    return {"locked_until": until, "delay_s": delay, "failures": fails}


def login_succeeded(username: str, ip: str = "unknown") -> None:
    with _lock, _conn() as c:
        c.execute("UPDATE login_attempts SET failures = 0, locked_until = NULL WHERE username = ?", (_key(username, ip),))


def list_collections(merchant_id: str) -> list[dict[str, Any]]:
    with _lock, _conn() as c:
        rows = c.execute("SELECT * FROM flex_collections WHERE merchant_id = ? ORDER BY batch_date", (merchant_id,)).fetchall()
    return [dict(r) for r in rows]


def demo_flag(merchant_id: str, flag: str) -> bool:
    with _lock, _conn() as c:
        return c.execute("SELECT 1 FROM demo_flags WHERE merchant_id = ? AND flag = ?", (merchant_id, flag)).fetchone() is not None


def set_demo_flag(merchant_id: str, flag: str, on: bool) -> None:
    with _lock, _conn() as c:
        if on:
            c.execute("INSERT OR IGNORE INTO demo_flags (merchant_id, flag) VALUES (?, ?)", (merchant_id, flag))
        else:
            c.execute("DELETE FROM demo_flags WHERE merchant_id = ? AND flag = ?", (merchant_id, flag))


def review_stats() -> dict[str, Any]:
    """Outcome stats for the fraud review queue: referral rate, % cleared, median time to resolve."""
    with _lock, _conn() as c:
        cases = [dict(r) for r in c.execute(
            "SELECT q.id, q.status, q.created_at, o.outcome, o.resolved_at FROM review_queue q "
            "LEFT JOIN review_outcomes o ON o.case_id = q.id").fetchall()]
        decided = c.execute("SELECT COUNT(DISTINCT subject) FROM audit_logs WHERE event_type = 'UNDERWRITING_DECISION'").fetchone()[0]
    resolved = [x for x in cases if x["outcome"]]
    hours = sorted((datetime.fromisoformat(x["resolved_at"]) - datetime.fromisoformat(x["created_at"])).total_seconds() / 3600
                   for x in resolved)
    med = (hours[len(hours) // 2] if len(hours) % 2 else (hours[len(hours) // 2 - 1] + hours[len(hours) // 2]) / 2) if hours else None
    return {"referrals": len(cases), "merchants_decided": int(decided),
            "referral_rate_pct": round(len(cases) / decided * 100, 1) if decided else None,
            "resolved": len(resolved), "open": sum(1 for x in cases if x["status"] == "OPEN"),
            "cleared_pct": round(sum(1 for x in resolved if x["outcome"] == "CLEAR") / len(resolved) * 100, 1) if resolved else None,
            "median_hours_to_resolve": round(med, 2) if med is not None else None,
            "definition": "referral rate = review cases / distinct merchants with an underwriting decision; "
                          "% cleared = CLEAR outcomes / resolved cases"}


# ---------- self-serve accounts (mobile + OTP sign-up, MPIN login) ----------
OTP_TTL_S = 300
OTP_MAX_ATTEMPTS = 5
OTP_MAX_SENDS_PER_HOUR = 5


def _mpin_hash(mpin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", mpin.encode(), bytes.fromhex(salt), 200_000).hex()


def otp_issue(mobile: str) -> str | None:
    """Store a hashed 6-digit OTP (5 min). Returns the code for the SMS gateway, or None when the hourly send cap is hit."""
    import secrets
    now = _now()
    code = f"{secrets.randbelow(10**6):06d}"
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM otp_codes WHERE mobile = ?", (mobile,)).fetchone()
        sent, start = 1, now
        if r and (now - datetime.fromisoformat(r["window_start"])).total_seconds() < 3600:
            if r["sent_count"] >= OTP_MAX_SENDS_PER_HOUR:
                return None
            sent, start = r["sent_count"] + 1, datetime.fromisoformat(r["window_start"])
        c.execute("INSERT OR REPLACE INTO otp_codes VALUES (?,?,?,?,?,?)",
                  (mobile, _sha(mobile + code), (now + timedelta(seconds=OTP_TTL_S)).isoformat(), 0, sent, start.isoformat()))
    return code


def otp_verify(mobile: str, code: str) -> str:
    """'ok' (and the code is consumed), 'expired', 'invalid' or 'locked'."""
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM otp_codes WHERE mobile = ?", (mobile,)).fetchone()
        if not r or datetime.fromisoformat(r["expires_at"]) < _now():
            return "expired"
        if r["attempts"] >= OTP_MAX_ATTEMPTS:
            return "locked"
        if not hmac.compare_digest(r["code_hash"], _sha(mobile + code)):
            c.execute("UPDATE otp_codes SET attempts = attempts + 1 WHERE mobile = ?", (mobile,))
            return "invalid"
        c.execute("UPDATE otp_codes SET expires_at = ? WHERE mobile = ?", (_now().isoformat(), mobile))
    return "ok"


def user_create(mobile: str, name: str, mpin: str, language: str) -> dict[str, Any] | None:
    salt = os.urandom(16).hex()
    uid = "m_" + uuid.uuid4().hex[:12]
    try:
        with _lock, _conn() as c:
            c.execute("INSERT INTO app_users (user_id, mobile, name, mpin_hash, mpin_salt, language, created_at) VALUES (?,?,?,?,?,?,?)",
                      (uid, mobile, name, _mpin_hash(mpin, salt), salt, language, _now().isoformat()))
    except sqlite3.IntegrityError:
        return None
    append_audit("ACCOUNT_CREATED", uid, decision="OK", details={"channel": "app"})
    return user_get(uid)


def _user_row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if not r:
        return None
    d = {k: r[k] for k in ("user_id", "mobile", "name", "language", "created_at")}
    d["business"] = json.loads(r["business_json"]) if r["business_json"] else None
    return d


def user_get(user_id: str) -> dict[str, Any] | None:
    with _lock, _conn() as c:
        return _user_row(c.execute("SELECT * FROM app_users WHERE user_id = ?", (user_id,)).fetchone())


def user_by_mobile(mobile: str) -> dict[str, Any] | None:
    with _lock, _conn() as c:
        return _user_row(c.execute("SELECT * FROM app_users WHERE mobile = ?", (mobile,)).fetchone())


def user_check_mpin(mobile: str, mpin: str) -> dict[str, Any] | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM app_users WHERE mobile = ?", (mobile,)).fetchone()
    if not r or not hmac.compare_digest(r["mpin_hash"], _mpin_hash(mpin, r["mpin_salt"])):
        return None
    return _user_row(r)


def user_set_mpin(mobile: str, mpin: str) -> bool:
    salt = os.urandom(16).hex()
    with _lock, _conn() as c:
        n = c.execute("UPDATE app_users SET mpin_hash = ?, mpin_salt = ? WHERE mobile = ?", (_mpin_hash(mpin, salt), salt, mobile)).rowcount
    return n > 0


def user_set_business(user_id: str, business: dict[str, Any]) -> None:
    with _lock, _conn() as c:
        c.execute("UPDATE app_users SET business_json = ? WHERE user_id = ?", (json.dumps(business), user_id))
    append_audit("BUSINESS_LINKED", user_id, decision="OK", details={"category": business.get("category_key")})


def user_set_language(user_id: str, language: str) -> None:
    with _lock, _conn() as c:
        c.execute("UPDATE app_users SET language = ? WHERE user_id = ?", (language, user_id))


def users_with_business() -> list[dict[str, Any]]:
    with _lock, _conn() as c:
        rows = c.execute("SELECT * FROM app_users WHERE business_json IS NOT NULL").fetchall()
    return [_user_row(r) for r in rows]
