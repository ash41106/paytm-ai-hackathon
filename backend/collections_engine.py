"""Flex-EDI collections layer (modelled): data hygiene, T+1 settlement batches, refund netting, an idempotent daily
collection ledger, a backup UPI-Autopay trigger and a sales-diversion alert.

What is real vs modelled: the rules here run on the persona's real (synthetic) transaction stream; the split from the
lender's escrow/settlement account, the UPI-Autopay mandate itself and the PA reconciliation file are NOT integrated
(see HANDOVER "Production roadmap").
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median
from typing import Any, Iterable

import pandas as pd

import flex_edi_engine as fx

REVERSAL_KINDS = ("refund", "chargeback", "reversal")
HOLIDAYS: frozenset[date] = frozenset()   # bank holidays from the PA's calendar (none in the demo window)
BACKUP_MANDATE_AFTER = 7                  # consecutive batches with ₹0 collected (balance outstanding) -> backup mandate
DIVERSION_DROP = 0.5                      # trailing-7-day sales below 50% of the prior 28 days' weekly median...
DIVERSION_ACTIVE_DAYS = 6                 # ...while the Soundbox/app shows activity on >= 6 of those 7 days


def clean_daily(df: pd.DataFrame, upi: str, days: list[date],
                outage_dates: Iterable[date] = ()) -> tuple[list[tuple[date, float]], dict[str, Any]]:
    """Data hygiene before any replay:
    1. dedupe on `txn_id` (the UTR) when present; without ids nothing is guessed away;
    2. net refunds / chargebacks / reversals paid out by the merchant against that day's inflow
       (a negative day carries into the next day, it is never treated as a sale);
    3. drop Soundbox/PA outage days from the series instead of counting them as zero-sales days."""
    n0 = len(df)
    if "txn_id" in df.columns:
        df = df.drop_duplicates("txn_id")
    dups = n0 - len(df)
    kind = df["kind"] if "kind" in df.columns else pd.Series("inflow", index=df.index)
    inflow = df[(df["payee"] == upi) & ~kind.isin(REVERSAL_KINDS)]
    rev = df[(df["payer"] == upi) & kind.isin(REVERSAL_KINDS)]
    gross = inflow.groupby(inflow["ts"].dt.date)["amount"].sum()
    refunds = rev.groupby(rev["ts"].dt.date)["amount"].sum()
    out_set = set(outage_dates)
    series, carry_neg = [], 0.0
    for d in days:
        if d in out_set:
            continue
        net = float(gross.get(d, 0.0)) - float(refunds.get(d, 0.0)) - carry_neg
        carry_neg = max(0.0, -net)
        series.append((d, max(0.0, net)))
    report = {"txns_in": n0, "duplicates_removed": dups, "dedupe_key": "txn_id" if "txn_id" in df.columns else None,
              "refunds_netted_inr": round(float(refunds.sum()) if len(refunds) else 0.0, 2),
              "outage_days_excluded": len(out_set & set(days)), "history_days": len(series),
              "thin_history": len(series) < fx.MIN_HISTORY_DAYS}
    return series, report


def next_business_day(d: date) -> date:
    n = d + timedelta(days=1)
    while n.weekday() == 6 or n in HOLIDAYS:  # no PA payout on Sundays / bank holidays
        n += timedelta(days=1)
    return n


def t1_batches(daily: list[tuple[date, float]]) -> list[dict[str, Any]]:
    """Group sales dates into the T+1 payout batch they settle in."""
    out: dict[date, dict[str, Any]] = {}
    for d, amt in daily:
        b = out.setdefault(next_business_day(d), {"batch_date": next_business_day(d), "sales_dates": [], "net_inr": 0.0})
        b["sales_dates"].append(d.isoformat())
        b["net_inr"] += amt
    return [out[k] for k in sorted(out)]


def run_collections(merchant_id: str, batches: list[dict[str, Any]], total: float, flex_pct: float,
                    floor: float = fx.DEFAULT_FLOOR, cap: float = fx.DEFAULT_CAP) -> dict[str, Any]:
    """Apply the Flex rule per payout batch. Each record has an idempotency key merchant:batch_date."""
    out, carry, zero_run, rows, events = total, 0.0, 0, [], []
    for b in batches:
        ded, short, carry = fx.flex_step(b["net_inr"], flex_pct, floor, cap, carry)
        ded = round(min(ded, out), 2)
        out = round(out - ded, 2)
        zero_run = zero_run + 1 if (ded == 0 and out > 0) else 0
        bd = b["batch_date"].isoformat()
        rows.append({"collection_id": f"{merchant_id}:{bd}", "merchant_id": merchant_id, "batch_date": bd,
                     "sales_dates": ",".join(b["sales_dates"]), "net_settlement_inr": round(b["net_inr"], 2),
                     "deduction_inr": ded, "carried_forward_inr": round(carry, 2), "outstanding_inr": out})
        if zero_run == BACKUP_MANDATE_AFTER:
            events.append({"type": "BACKUP_MANDATE_TRIGGER", "batch_date": bd,
                           "text": f"{BACKUP_MANDATE_AFTER} payout batches in a row with ₹0 collected: notify the merchant, "
                                   f"then present the disclosed backup UPI-Autopay mandate (capped at the daily cap)."})
    return {"rows": rows, "events": events, "outstanding_inr": out, "carry_inr": round(carry, 2)}


def diversion_alerts(daily: list[tuple[date, float]], active_dates: set[date]) -> list[dict[str, Any]]:
    """Sales diversion: Soundbox settlements fall sharply while the merchant is visibly still trading
    (device heartbeat / app activity), i.e. sales may be routed to another QR, a personal VPA or cash."""
    vals = [a for _, a in daily]
    alerts = []
    for i in range(35, len(daily) + 1):
        last7 = sum(vals[i - 7:i])
        prior = [sum(vals[j - 7:j]) for j in range(i - 28, i - 6)]
        base = median(prior) if prior else 0.0
        active = sum(1 for d, _ in daily[i - 7:i] if d in active_dates)
        if base > 0 and last7 < DIVERSION_DROP * base and active >= DIVERSION_ACTIVE_DAYS:
            alerts.append({"type": "SALES_DIVERSION_SUSPECTED", "as_of": daily[i - 1][0].isoformat(),
                           "last_7d_inr": round(last7, 2), "baseline_7d_inr": round(base, 2),
                           "drop_pct": round((1 - last7 / base) * 100, 1), "active_days_of_7": active,
                           "action": "Ops review; if confirmed, trigger the backup mandate for the conversion phase."})
    return alerts
