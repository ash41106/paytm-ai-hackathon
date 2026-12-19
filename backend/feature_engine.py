"""Cash-flow health features and the 14-day working-capital dip forecaster."""
from __future__ import annotations

from datetime import timedelta
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd

from data_generator import PERSONAS, DAYS, END_DATE, get_transactions, daily_settlements


def _safe_ratio(num: float, den: float, default: float) -> float:
    """num/den that never returns NaN or inf (a zero, NaN or inf denominator gives `default`)."""
    if not np.isfinite(num) or not np.isfinite(den) or den == 0:
        return float(default)
    r = num / den
    return float(r) if np.isfinite(r) else float(default)


# Worst-case value used for a volatility/CV that cannot be measured (fewer than 2 points or zero mean).
MAX_VOLATILITY = 3.0


def features_from_inflow(inflow: pd.DataFrame, daily: pd.Series, days: int = DAYS, refunds_inr: float = 0.0,
                         as_of=None) -> dict[str, float]:
    """Cash-flow features from a merchant's inflow transactions (columns ts, payer, amount) and daily settlements.

    Every ratio is guarded, so the output never contains NaN or inf, even for zero or one transaction.
    """
    amounts = inflow["amount"].astype(float) if len(inflow) else pd.Series(dtype=float)
    total = max(0.0, (float(amounts.sum()) if len(amounts) else 0.0) - refunds_inr)  # refunds/chargebacks netted
    as_of = as_of or END_DATE
    first = inflow["ts"].min().date() if len(inflow) else as_of
    history_days = int(min(days, max(0, (as_of - first).days + 1)))
    n = int(len(inflow))
    daily_vals = pd.Series(np.nan_to_num(np.asarray(daily.values, dtype=float), nan=0.0, posinf=0.0, neginf=0.0),
                           index=pd.to_datetime(daily.index))
    active_days = int((daily_vals > 0).sum())

    payer_counts = inflow["payer"].value_counts() if n else pd.Series(dtype=int)
    repeat_payers = payer_counts[payer_counts >= 2].index
    # share of transactions made by payers who paid 2+ times (drives the model)
    repeat_sales_share = _safe_ratio(float(inflow["payer"].isin(repeat_payers).sum()) if n else 0.0, n, 0.0)
    # share of distinct customers who came back at least once (shown for context)
    repeat_customer_share = _safe_ratio(float(len(repeat_payers)), float(payer_counts.size), 0.0)

    avg_ticket = _safe_ratio(total, n, 0.0)
    ticket_cv = _safe_ratio(float(amounts.std()) if n >= 2 else 0.0, avg_ticket, 0.0) if n >= 2 else 0.0

    # Week-to-week trading-hours consistency: overlap (histogram intersection) of each week's
    # hour-of-day sales pattern with the merchant's own 90-day pattern, averaged over weeks with >= 5 sales.
    trading_hours_consistency = 0.0
    if n:
        hrs = inflow["ts"].dt.hour
        week = (inflow["ts"] - inflow["ts"].min()).dt.days // 7
        overall = hrs.value_counts().reindex(range(24), fill_value=0).astype(float)
        overall /= overall.sum()
        overlaps = []
        for _, h in hrs.groupby(week):
            if len(h) < 5:
                continue
            dist = h.value_counts().reindex(range(24), fill_value=0).astype(float)
            overlaps.append(float(np.minimum(dist / dist.sum(), overall).sum()))
        trading_hours_consistency = float(np.mean(overlaps)) if overlaps else 0.0

    dmean = float(daily_vals.mean()) if len(daily_vals) else 0.0
    dstd = float(daily_vals.std()) if len(daily_vals) >= 2 else float("nan")
    cashflow_volatility_index = min(MAX_VOLATILITY, _safe_ratio(dstd, dmean, MAX_VOLATILITY))

    return {
        # a younger merchant's monthly GMV is measured over its own history, not diluted over 90 days
        "monthly_gmv": round(total / max(history_days, 1) * 30, 2) if history_days < days else round(total / days * 30, 2),
        "history_days": history_days,
        "gmv_90d": round(total, 2),
        "txn_count_90d": n,
        "unique_payers": int(payer_counts.size),
        "active_days": active_days,
        "active_days_ratio": round(active_days / days, 4),
        "repeat_sales_share": round(repeat_sales_share, 4),
        "repeat_customer_share": round(repeat_customer_share, 4),
        "avg_ticket_size": round(avg_ticket, 2),
        "ticket_cv": round(ticket_cv, 4),
        "trading_hours_consistency": round(trading_hours_consistency, 4),
        "cashflow_volatility_index": round(cashflow_volatility_index, 4),
    }


@lru_cache(maxsize=512)
def compute_features(persona_id: str, outage_dates: tuple = ()) -> dict[str, float]:
    """Same data hygiene as the Flex replay (collections_engine.clean_daily): refunds/chargebacks/reversals netted,
    outage days dropped (missing, not zero)."""
    import collections_engine
    df = get_transactions(persona_id)
    upi = PERSONAS[persona_id]["upi"]
    kind = df["kind"] if "kind" in df.columns else pd.Series("inflow", index=df.index)
    rev = collections_engine.REVERSAL_KINDS
    inflow = df[(df["payee"] == upi) & ~kind.isin(rev)]
    refunds = float(df[(df["payer"] == upi) & kind.isin(rev)]["amount"].sum())
    days = list(daily_settlements(persona_id).index)
    clean, _ = collections_engine.clean_daily(df, upi, days, outage_dates)
    daily = pd.Series([a for _, a in clean], index=[d for d, _ in clean])
    return features_from_inflow(inflow, daily, refunds_inr=refunds)


@lru_cache(maxsize=512)
def forecast_14d(persona_id: str) -> dict[str, Any]:
    """Exponential smoothing on the de-seasonalised level x day-of-week seasonality.

    A crunch is the lowest 3-day forecast window against the 90-day baseline run-rate,
    plus the merchant's average weekly restock outflow that falls due in that window.
    """
    daily = daily_settlements(persona_id)
    s = pd.Series(daily.values, index=pd.to_datetime(daily.index))
    overall = s.mean() or 1.0
    dow_factor = (s.groupby(s.index.day_of_week).mean() / overall).reindex(range(7), fill_value=1.0)
    dow_factor = dow_factor.replace(0, 1.0)
    deseason = s / s.index.day_of_week.map(dow_factor).values

    alpha, beta = 0.25, 0.05  # Holt's linear (level + damped trend)
    level, trend = float(deseason.iloc[:7].mean()), 0.0
    for v in deseason.values:
        prev = level
        level = alpha * v + (1 - alpha) * (level + trend)
        trend = beta * (level - prev) + (1 - beta) * trend
    phi = 0.9

    history = [{"date": d.strftime("%Y-%m-%d"), "actual": round(float(v), 2)} for d, v in s.items()]
    fc = []
    damp = 0.0
    for h in range(1, 15):
        damp += phi ** h
        d = pd.Timestamp(END_DATE) + timedelta(days=h)
        val = max(0.0, (level + damp * trend) * float(dow_factor[d.weekday()]))
        fc.append({"date": d.strftime("%Y-%m-%d"), "forecast": round(val, 2),
                   "lower": round(val * 0.78, 2), "upper": round(val * 1.22, 2)})

    vals = np.array([f["forecast"] for f in fc])
    roll3 = np.convolve(vals, np.ones(3), "valid")
    i = int(np.argmin(roll3))
    df = get_transactions(persona_id)
    upi = PERSONAS[persona_id]["upi"]
    weekly_outflow = float(df[df["payer"] == upi]["amount"].sum()) / DAYS * 7
    restock_due = weekly_outflow * 0.45  # share of weekly restock usually paid in a 3-day window
    # shortfall vs normal run-rate in the weakest 3 days + part of the restock bill due then
    gap = max(0.0, overall * 3 - float(roll3[i])) + 0.5 * restock_due
    gap = round(gap, -2)
    crunch = gap > overall * 0.8
    days_ahead = i + 1
    msg = (f"Predicted ₹{gap:,.0f} inventory restock gap in {days_ahead} days "
           f"({fc[i]['date']} → {fc[i + 2]['date']})") if crunch else "No working-capital crunch predicted in the next 14 days"
    return {
        "history": history,
        "forecast": fc,
        "baseline_daily": round(float(overall), 2),
        "crunch_detected": bool(crunch),
        "crunch_gap_inr": gap if crunch else 0.0,
        "crunch_start": fc[i]["date"],
        "crunch_end": fc[i + 2]["date"],
        "crunch_in_days": days_ahead,
        "message": msg,
        "method": "Holt damped-trend exponential smoothing (α=0.25, β=0.05, φ=0.9) × day-of-week seasonality",
    }
