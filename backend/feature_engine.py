"""Cash-flow health features and the 14-day working-capital dip forecaster."""
from __future__ import annotations

from datetime import timedelta
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd

from data_generator import PERSONAS, DAYS, END_DATE, get_transactions, daily_settlements


@lru_cache(maxsize=8)
def compute_features(persona_id: str) -> dict[str, float]:
    df = get_transactions(persona_id)
    upi = PERSONAS[persona_id]["upi"]
    inflow = df[df["payee"] == upi]
    daily = daily_settlements(persona_id)

    total = float(inflow["amount"].sum())
    monthly_gmv = total / DAYS * 30
    active_days_ratio = float((daily > 0).sum() / DAYS)

    payer_counts = inflow["payer"].value_counts()
    repeat_payers = payer_counts[payer_counts >= 2].index
    repeat_customer_ratio = float(inflow["payer"].isin(repeat_payers).mean())

    avg_ticket = float(inflow["amount"].mean())
    ticket_cv = float(inflow["amount"].std() / avg_ticket)

    hours = inflow["ts"].dt.hour.value_counts()
    peak_hour_consistency = float(hours.nlargest(6).sum() / hours.sum())

    dser = pd.Series(daily.values, index=pd.to_datetime(daily.index))
    is_we = dser.index.weekday >= 5
    weekday_mean = float(dser[~is_we].mean()) or 1.0
    weekend_vs_weekday_ratio = float(dser[is_we].mean() / weekday_mean)

    cashflow_volatility_index = float(dser.std() / dser.mean())

    return {
        "monthly_gmv": round(monthly_gmv, 2),
        "gmv_90d": round(total, 2),
        "txn_count_90d": int(len(inflow)),
        "unique_payers": int(payer_counts.size),
        "active_days": int((daily > 0).sum()),
        "active_days_ratio": round(active_days_ratio, 4),
        "repeat_customer_ratio": round(repeat_customer_ratio, 4),
        "avg_ticket_size": round(avg_ticket, 2),
        "ticket_cv": round(ticket_cv, 4),
        "peak_hour_consistency": round(peak_hour_consistency, 4),
        "weekend_vs_weekday_ratio": round(weekend_vs_weekday_ratio, 4),
        "cashflow_volatility_index": round(cashflow_volatility_index, 4),
    }


@lru_cache(maxsize=8)
def forecast_14d(persona_id: str) -> dict[str, Any]:
    """Exponential smoothing on the de-seasonalised level x day-of-week seasonality.

    A crunch is the lowest 3-day forecast window against the 90-day baseline run-rate,
    plus the merchant's average weekly restock outflow that falls due in that window.
    """
    daily = daily_settlements(persona_id)
    s = pd.Series(daily.values, index=pd.to_datetime(daily.index))
    overall = s.mean() or 1.0
    dow_factor = (s.groupby(s.index.weekday).mean() / overall).reindex(range(7), fill_value=1.0)
    dow_factor = dow_factor.replace(0, 1.0)
    deseason = s / s.index.weekday.map(dow_factor).values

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
