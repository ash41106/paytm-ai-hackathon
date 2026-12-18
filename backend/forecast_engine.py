"""14-day cash-flow forecast, crunch detection on COMMITTED outflows, backtest, and the proactive-offer plan.

Crunch definition (a cash-balance model, not "sales dip vs average"):
    balance_t = opening_cash + Σ inflow_P20 − Σ committed_outflows   (t = 1..14)
    crunch  <=> balance_t < 0 for some t (committed payments cannot be met from cautious sales + cash)
    gap     = min_buffer − min_t balance_t  (the amount that restores a 2-day buffer at the low point)
* inflow_P20: point forecast × the empirical 20th-percentile ratio actual/forecast from rolling backtests.
* committed outflows: recurring supplier/rent/bill payments in the merchant's own UPI outflows (a payee paid at least
  4 times in 90 days), projected on their usual weekday (weekly) or day of month (monthly) at the median amount.
* opening_cash: the last 7 days of net inflow (sales − all outflows), floored at 0. We do not see the bank balance:
  this is a conservative proxy and is stated in the output.
* min_buffer: 2 days of median sales.
Bands are the empirical P10-P90 of backtest residual ratios; festivals in the horizon widen them.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd

from data_generator import END_DATE, PERSONAS, daily_settlements, get_transactions

MIN_HISTORY_DAYS = 30
HORIZON = 14
ALPHA, BETA, PHI = 0.25, 0.05, 0.9
BUFFER_DAYS = 2.0
RECURRING_MIN_PAYMENTS = 4
FESTIVAL_BAND_WIDEN = 1.5
# national festival calendar (dates for 2026-27); a regional calendar is a roadmap item
FESTIVALS: dict[str, str] = {
    "2026-03-04": "Holi", "2026-03-20": "Eid al-Fitr", "2026-08-28": "Raksha Bandhan", "2026-09-04": "Janmashtami",
    "2026-10-20": "Dussehra", "2026-11-08": "Diwali", "2026-12-25": "Christmas", "2027-01-01": "New Year",
    "2027-01-14": "Makar Sankranti", "2027-03-22": "Holi", "2027-03-10": "Eid al-Fitr",
}
FESTIVAL_WINDOW = 3          # days either side of a festival
MIN_LEAD_DAYS = 4            # crunch must be >= 4 days away: 2-day nudge lead + 1-day disbursal + 1 day to use the cash
NUDGE_LEAD_DAYS = 2          # send T-2 days before the crunch
NUDGE_CAP_DAYS = 14          # at most one nudge per merchant per 14 days
QUIET_START, QUIET_END = 21, 9   # no nudges 21:00-09:00 IST; send at 10:00
MIN_OFFER, OFFER_STEP = 5000, 1000
SEND_HOUR = 10               # nudges go out at 10:00 IST (outside quiet hours)
BRIDGE_AFTER_DAYS = 7        # suggested free early repayment: a week after the crunch low point


def _holt_dow(s: pd.Series, horizon: int) -> list[float]:
    overall = s.mean() or 1.0
    dow = (s.groupby(s.index.day_of_week).mean() / overall).reindex(range(7), fill_value=1.0).replace(0, 1.0)
    deseason = s / s.index.day_of_week.map(dow).values
    level, trend = float(deseason.iloc[:7].mean()), 0.0
    for v in deseason.values:
        prev = level
        level = ALPHA * v + (1 - ALPHA) * (level + trend)
        trend = BETA * (level - prev) + (1 - BETA) * trend
    out, damp, last = [], 0.0, s.index[-1]
    for h in range(1, horizon + 1):
        damp += PHI ** h
        d = last + timedelta(days=h)
        out.append(max(0.0, (level + damp * trend) * float(dow[d.weekday()])))
    return out


def _festival_days(d: date) -> str | None:
    for k, name in FESTIVALS.items():
        if abs((date.fromisoformat(k) - d).days) <= FESTIVAL_WINDOW:
            return name
    return None


def backtest(s: pd.Series, horizon: int = HORIZON, min_train: int = 45, step: int = 3) -> dict[str, Any]:
    """Rolling-origin backtest: fit on s[:t], forecast `horizon` days, compare with what happened."""
    ratios, abs_err, actual_sum, origins = [], 0.0, 0.0, 0
    for t in range(min_train, len(s) - horizon + 1, step):
        f = np.array(_holt_dow(s.iloc[:t], horizon))
        a = s.iloc[t:t + horizon].values
        abs_err += float(np.abs(a - f).sum())
        actual_sum += float(a.sum())
        ratios += [float(x / y) for x, y in zip(a, f) if y > 0]
        origins += 1
    if not ratios:
        return {"origins": 0, "wape_pct": None, "q10": 0.75, "q20": 0.8, "q90": 1.25, "coverage_p10_p90_pct": None}
    q10, q20, q90 = (float(np.quantile(ratios, q)) for q in (0.10, 0.20, 0.90))
    cover = float(np.mean([(q10 <= r <= q90) for r in ratios]) * 100)
    return {"origins": origins, "horizon_days": horizon, "wape_pct": round(abs_err / actual_sum * 100, 1) if actual_sum else None,
            "q10": round(q10, 3), "q20": round(q20, 3), "q90": round(q90, 3), "coverage_p10_p90_pct": round(cover, 1)}


def committed_outflows(df: pd.DataFrame, me: str, last_day: date, horizon: int = HORIZON) -> list[dict[str, Any]]:
    """Recurring payments projected into the horizon (weekly on the usual weekday, or monthly on the usual date)."""
    kind = df["kind"] if "kind" in df.columns else pd.Series("outflow", index=df.index)
    out = df[(df["payer"] == me) & ~kind.isin(("refund", "chargeback", "reversal"))]
    items = []
    for payee, g in out.groupby("payee"):
        if len(g) < RECURRING_MIN_PAYMENTS:
            continue
        days = g["ts"].dt.date
        gaps = np.diff(sorted(set(days)))
        med_gap = float(np.median([x.days for x in gaps])) if len(gaps) else 99
        amt = float(g["amount"].median())
        if med_gap <= 10:     # weekly (or more often): usual weekday
            wd = int(g["ts"].dt.day_of_week.mode().iloc[0])
            dates = [last_day + timedelta(days=h) for h in range(1, horizon + 1) if (last_day + timedelta(days=h)).weekday() == wd]
            cadence = "weekly"
        elif med_gap <= 40:   # monthly: usual day of month
            dom = int(g["ts"].dt.day.mode().iloc[0])
            dates = [last_day + timedelta(days=h) for h in range(1, horizon + 1) if (last_day + timedelta(days=h)).day == dom]
            cadence = "monthly"
        else:
            continue
        for d in dates:
            items.append({"date": d.isoformat(), "payee_masked": payee[:2] + "***@" + payee.split("@")[-1],
                          "amount": round(amt, 2), "cadence": cadence})
    return sorted(items, key=lambda x: x["date"])


def forecast_from(s: pd.Series, df: pd.DataFrame, me: str, outage_dates: frozenset = frozenset(),
                  opening_cash: float | None = None) -> dict[str, Any]:
    """`opening_cash`: the merchant's actual bank balance if they entered it (or via Account Aggregator);
    otherwise the last-7-days net UPI inflow proxy is used."""
    s = s[~s.index.isin(pd.to_datetime(sorted(outage_dates)))] if outage_dates else s  # outages are missing, not ₹0
    history = [{"date": d.strftime("%Y-%m-%d"), "actual": round(float(v), 2)} for d, v in s.items()]
    if len(s) < MIN_HISTORY_DAYS:
        return {"history": history, "forecast": [], "cold_start": True, "baseline_daily": round(float(s.mean() or 0), 2),
                "crunch_detected": False, "crunch_gap_inr": 0.0, "crunch_start": None, "crunch_end": None,
                "crunch_in_days": None, "committed_outflows": [], "backtest": None, "festivals_in_horizon": [],
                "message": f"Only {len(s)} days of history: no forecast yet (cohort prior used for limits; forecast "
                           f"starts at {MIN_HISTORY_DAYS} days).", "method": "cold start", "cash_model": None}
    last = s.index[-1].date()
    point = _holt_dow(s, HORIZON)
    bt = backtest(s)
    # festival uplift measured on the merchant's own history (festival window vs median), shrunk 50%
    fest_hist = [v for d, v in s.items() if _festival_days(d.date())]
    med = float(s.median()) or 1.0
    uplift = 1 + 0.5 * (float(np.mean(fest_hist)) / med - 1) if fest_hist else 1.0
    uplift = min(max(uplift, 0.8), 1.5)
    fc, fests = [], []
    for h, p in enumerate(point, start=1):
        d = last + timedelta(days=h)
        fest = _festival_days(d)
        mult = uplift if fest else 1.0
        widen = FESTIVAL_BAND_WIDEN if fest else 1.0
        if fest and fest not in fests:
            fests.append(fest)
        v = p * mult
        lo = v * max(0.0, 1 - (1 - bt["q10"]) * widen)
        hi = v * (1 + (bt["q90"] - 1) * widen)
        fc.append({"date": d.isoformat(), "forecast": round(v, 2), "lower": round(lo, 2), "upper": round(hi, 2),
                   "p20": round(v * bt["q20"], 2), "festival": fest})
    commits = committed_outflows(df, me, last)
    out_by_day: dict[str, float] = {}
    for c in commits:
        out_by_day[c["date"]] = out_by_day.get(c["date"], 0.0) + c["amount"]
    kind = df["kind"] if "kind" in df.columns else pd.Series("inflow", index=df.index)
    recent = df[df["ts"].dt.date > last - timedelta(days=7)]
    net7 = float(recent[recent["payee"] == me]["amount"].sum() - recent[(recent["payer"] == me) & ~kind.loc[recent.index].isin(("refund",))]["amount"].sum())
    opening_source = "merchant_entered" if opening_cash is not None else "proxy_net_upi_7d"
    opening = float(opening_cash) if opening_cash is not None else max(0.0, net7)
    buffer = round(BUFFER_DAYS * med, 2)

    def walk(key: str):
        bal, path, low, low_i = opening, [], float("inf"), 0
        for i, f in enumerate(fc):
            bal += f[key] - out_by_day.get(f["date"], 0.0)
            path.append(round(float(bal), 2))
            if bal < low:
                low, low_i = bal, i
        return path, low, low_i
    path, low, low_i = walk("p20")              # cautious path decides IF there is a crunch
    path_pt, low_pt, _ = walk("forecast")       # expected path sizes the default offer
    first_neg = next((i for i, b in enumerate(path) if b < 0), None)
    crunch = first_neg is not None
    gap = float(np.ceil((buffer - low) / 100) * 100) if crunch else 0.0
    gap_point = float(np.ceil(max(0.0, buffer - low_pt) / 100) * 100) if crunch else 0.0
    start = fc[first_neg]["date"] if crunch else None
    msg = (f"Committed payments (₹{sum(out_by_day.values()):,.0f} in 14 days) exceed cautious (P20) sales from "
           f"{start}: ₹{gap:,.0f} would restore a 2-day cash buffer at the low point ({fc[low_i]['date']}).") if crunch else \
        "No working-capital crunch: cautious (P20) sales cover committed payments for the next 14 days"
    return {
        "history": history, "forecast": fc, "cold_start": False,
        "baseline_daily": round(float(s.mean()), 2),
        "crunch_detected": crunch, "crunch_gap_inr": gap, "gap_p20_inr": gap, "gap_point_inr": gap_point,
        "crunch_start": start, "crunch_end": fc[low_i]["date"] if crunch else None,
        "crunch_in_days": (first_neg + 1) if crunch else None,
        "committed_outflows": commits, "festivals_in_horizon": fests, "festival_uplift": round(uplift, 3),
        "cash_model": {"opening_cash_inr": round(opening, 2), "opening_cash_source": opening_source,
                       "opening_cash_proxy_inr": round(max(0.0, net7), 2), "min_buffer_inr": buffer,
                       "balance_path": path, "balance_path_expected": path_pt,
                       "note": ("Opening cash entered by the merchant." if opening_cash is not None else
                                "Opening cash is assumed = the last 7 days of net UPI inflow (bank balance not visible); "
                                "enter your actual balance to refine.") + " Crunch test uses cautious (P20) sales."},
        "backtest": bt,
        "message": msg,
        "method": (f"Holt damped-trend (α={ALPHA}, β={BETA}, φ={PHI}) × day-of-week; bands = empirical P10–P90 of "
                   f"{bt['origins']} rolling backtests (WAPE {bt['wape_pct']}%); festival windows widened ×{FESTIVAL_BAND_WIDEN}"),
    }


@lru_cache(maxsize=8)
def forecast_14d(persona_id: str) -> dict[str, Any]:
    daily = daily_settlements(persona_id)
    s = pd.Series(daily.values, index=pd.to_datetime(daily.index))
    return forecast_from(s, get_transactions(persona_id), PERSONAS[persona_id]["upi"])


def offer_plan(fc: dict, limit: int, flex_pct: float, avg_daily_sales: float, has_active_sanction: bool,
               nudge_consent: bool, last_nudge_at: str | None, now_ist_hour: int, today: date | None = None,
               repay_days_fn=None, apr_pct: float | None = None, fit_fn=None) -> dict[str, Any]:
    """`fit_fn(amount) -> {"lender_id", "flex_pct", "apr_pct"} | None` finds a lender and Flex % whose all-in APR stays
    within the cap for that amount (a fixed fee on a short loan can breach it). The amount is stepped up by ₹1,000
    only as far as the slow-sales option; if nothing fits, the offer is suppressed (NO_COMPLIANT_PRICING)."""
    """Right-sized, right-timed offer and its delivery plan, with every suppression reason."""
    today = today or (END_DATE + timedelta(days=1))
    reasons = []
    if not fc.get("crunch_detected"):
        reasons.append("NO_CRUNCH")
    if limit <= 0:
        reasons.append("NOT_ELIGIBLE")
    if has_active_sanction:
        reasons.append("ACTIVE_LOAN")
    if fc.get("crunch_detected") and (fc.get("crunch_in_days") or 0) < MIN_LEAD_DAYS:
        reasons.append("TOO_SOON_TO_FUND")
    amount = upper = 0

    def size(g: float) -> int:
        return int(min(limit, max(MIN_OFFER, np.ceil(g / OFFER_STEP) * OFFER_STEP)))
    if fc.get("crunch_detected") and limit > 0:
        amount = size(fc.get("gap_point_inr") or fc["crunch_gap_inr"])   # default: the EXPECTED gap
        upper = max(amount, size(fc["crunch_gap_inr"]))                   # option: the slow-sales (P20) gap
    fit = None
    min_ticket_note = None
    if amount and fit_fn:
        a0 = amount
        while amount <= upper and (fit := fit_fn(amount)) is None:
            amount += OFFER_STEP
        if fit is None:
            reasons.append("NO_COMPLIANT_PRICING")
            amount = a0
        elif amount > a0:
            min_ticket_note = (f"₹{amount:,} is the smallest amount that keeps the all-in APR within 36% with a fixed "
                               f"processing fee (expected need ₹{a0:,}).")
        if fit:
            flex_pct = fit["flex_pct"]
            apr_pct = fit.get("apr_pct", apr_pct)
    if amount and repay_days_fn:  # the Flex engine's own replay (interest + seasonality), same as the KFS
        repay_days = int(repay_days_fn(amount, flex_pct))
    else:
        repay_days = int(np.ceil(amount / (avg_daily_sales * flex_pct / 100))) if amount and avg_daily_sales > 0 else None
    offer = None
    if amount:
        bridge_end = date.fromisoformat(fc.get("crunch_end") or fc["crunch_start"]) + timedelta(days=BRIDGE_AFTER_DAYS)
        bridge_days = (bridge_end - today).days
        offer = {"amount_inr": amount, "upper_amount_inr": upper, "flex_pct": flex_pct, "expected_repay_days": repay_days,
                 "lender_id": fit["lender_id"] if fit else None, "min_ticket_note": min_ticket_note,
                 "product": "Pre-approved working-capital loan with Flex-EDI (pay-as-you-earn)",
                 "headline": f"Get ₹{amount:,} before {fc['crunch_start']}"
                             + (f" (up to ₹{upper:,} if sales stay slow)" if upper > amount else "")
                             + f": repaid from {flex_pct:g}% of your daily sales in about {repay_days} days. No sales, no deduction.",
                 "bridge": {"repay_by": bridge_end.isoformat(), "days": bridge_days,
                            "interest_if_repaid_then_inr": round(amount * (apr_pct or 0) / 100 * bridge_days / 365, 2) if apr_pct else None,
                            "processing_fee_inr": fit.get("fee_inr") if fit else None,
                            "text": f"Only need it for the crunch? Repay early, free, by {bridge_end.isoformat()} "
                                    f"(~{bridge_days} days): interest only for the days used, no prepayment charge"
                                    + (f"; the one-time processing fee of ₹{fit['fee_inr']:,.0f} still applies."
                                       if fit and fit.get("fee_inr") else ".")}}
    delivery = None
    if not reasons and offer:
        send = date.fromisoformat(fc["crunch_start"]) - timedelta(days=NUDGE_LEAD_DAYS)
        send = max(send, today)
        quiet_now = QUIET_START <= now_ist_hour or now_ist_hour < QUIET_END
        if send == today and now_ist_hour >= SEND_HOUR:  # today's 10:00 slot has passed: next allowed slot
            send = today + timedelta(days=1)
        capped = bool(last_nudge_at and (send - date.fromisoformat(last_nudge_at[:10])).days < NUDGE_CAP_DAYS)
        if capped:
            reasons.append("FREQUENCY_CAP")
        channels = ["in_app"]
        if nudge_consent:
            channels.append("soundbox_voice_hi")
        else:
            reasons.append("NO_NUDGE_CONSENT_PUSH_AND_VOICE_SUPPRESSED")
        delivery = {
            "scheduled_at": f"{send.isoformat()}T{SEND_HOUR:02d}:00:00+05:30",   # single ISO timestamp, IST
            "quiet_hours_ist": f"{QUIET_START}:00–{QUIET_END:02d}:00",
            "quiet_hours_now": quiet_now,
            "channels": channels if not capped else [],
            "in_app_text": offer["headline"],
            "soundbox_voice_hi": (f"नमस्ते! अगले कुछ दिनों में आपको लगभग {amount:,} रुपये की ज़रूरत पड़ सकती है। Paytm ऐप में "
                                  f"पहले से मंज़ूर लोन देखें। बिक्री नहीं तो कटौती नहीं।") if nudge_consent and not capped else None,
            "opt_out": "Reply STOP in the app or say 'band karo' to the Soundbox; withdraw CREDIT_OFFER_NUDGE consent any time.",
            "frequency_cap": f"≤ 1 nudge per {NUDGE_CAP_DAYS} days",
        }
    blocking = [r for r in reasons if r not in ("NO_NUDGE_CONSENT_PUSH_AND_VOICE_SUPPRESSED", "FREQUENCY_CAP")]  # these only mute push/voice
    return {"show_offer": not blocking, "suppressed_reasons": reasons, "offer": offer, "delivery": delivery,
            "min_lead_days": MIN_LEAD_DAYS}
