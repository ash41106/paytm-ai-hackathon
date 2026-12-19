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

from data_generator import END_DATE, PERSONAS, daily_settlements, get_transactions, today as app_today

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
OFFER_STEP = 1000
SEND_HOUR = 10               # nudges go out at 10:00 IST (outside quiet hours)
BRIDGE_AFTER_DAYS = 7
BRIDGE_MIN_GAP_DAYS = 90     # at most one fee-free bridge per merchant per 90 days        # suggested free early repayment: a week after the crunch low point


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


@lru_cache(maxsize=512)
def forecast_14d(persona_id: str) -> dict[str, Any]:
    daily = daily_settlements(persona_id)
    s = pd.Series(daily.values, index=pd.to_datetime(daily.index))
    return forecast_from(s, get_transactions(persona_id), PERSONAS[persona_id]["upi"])


def offer_plan(fc: dict, limit: int, flex_pct: float, avg_daily_sales: float, has_active_sanction: bool,
               nudge_consent: bool, last_nudge_at: str | None, now_ist_hour: int, today: date | None = None,
               repay_days_fn=None, apr_pct: float | None = None, fit_fn=None,
               last_bridge_at: str | None = None, window_repaid_fn=None) -> dict[str, Any]:
    """Right-sized, right-timed BRIDGE offer and its delivery plan, with every suppression reason.

    Bridge product: principal = the expected gap rounded UP to ₹1,000 (the slow-sales gap is only an upper option),
    never inflated to fit pricing; tenure = the crunch window (+7 days); NO processing fee, so the all-in APR equals
    the lender's simple rate and early repayment costs only the interest for the days used.
    `fit_fn(amount) -> {"lender_id", "lender_name", "apr_pct"} | None` returns the cheapest compliant lender
    (rate <= the all-in cap); if none, the offer is WITHHELD (show_offer false, NO_COMPLIANT_PRICING)."""
    today = today or app_today()
    reasons = []
    if not fc.get("crunch_detected"):
        reasons.append("NO_CRUNCH")
    if limit <= 0:
        reasons.append("NOT_ELIGIBLE")
    if has_active_sanction:
        reasons.append("ACTIVE_LOAN")
    if fc.get("crunch_detected") and (fc.get("crunch_in_days") or 0) < MIN_LEAD_DAYS:
        reasons.append("TOO_SOON_TO_FUND")
    if last_bridge_at and (today - date.fromisoformat(last_bridge_at[:10])).days < BRIDGE_MIN_GAP_DAYS:
        reasons.append("BRIDGE_FREQUENCY_LIMIT")  # at most one fee-free bridge per 90 days
    amount = upper = 0

    def size(g: float) -> int:  # round UP to ₹1,000, never above the limit; never inflated for pricing; 0 stays 0
        return int(min(limit, np.ceil(max(0.0, g) / OFFER_STEP) * OFFER_STEP))
    if fc.get("crunch_detected") and limit > 0:
        # both are monotone non-increasing in opening cash; no fallback from one to the other
        amount = size(fc.get("gap_point_inr", fc["crunch_gap_inr"]))     # default: the EXPECTED gap (may be 0)
        upper = max(amount, size(fc["crunch_gap_inr"]))                   # option: the slow-sales (P20) gap
    offer = None
    if upper:
        window_end = date.fromisoformat(fc.get("crunch_end") or fc["crunch_start"]) + timedelta(days=BRIDGE_AFTER_DAYS)
        window_days = max(1, (window_end - today).days)
        fit = fit_fn(amount) if fit_fn else None
        if fit is None:
            reasons.append("NO_COMPLIANT_PRICING")   # withheld: no lender can price the bridge within the cap
        else:
            apr = fit["apr_pct"]
            base_amt = amount or upper   # expected need 0: only the slow-sales option is offered
            exp_days = int(repay_days_fn(base_amt, flex_pct)) if repay_days_fn else None
            repaid_win = round(min(base_amt, window_repaid_fn(window_days, flex_pct)), 2) if window_repaid_fn else None
            interest = round(amount * apr / 100 * window_days / 365, 2)
            interest_up = round(upper * apr / 100 * window_days / 365, 2)
            offer = {
                "product_code": "BRIDGE", "lender_id": fit["lender_id"], "lender_name": fit.get("lender_name"),
                "amount_inr": amount, "upper_amount_inr": upper, "flex_pct": flex_pct,
                "apr_pct": apr, "all_in_apr_pct": apr, "processing_fee_inr": 0.0,
                "tenure_days": window_days, "repay_by": window_end.isoformat(),
                "interest_if_held_to_end_inr": interest, "total_if_held_to_end_inr": round(amount + interest, 2),
                "upper_interest_if_held_to_end_inr": interest_up,
                "default_option": "expected" if amount else "slow_only",
                "expected_repaid_in_window_inr": repaid_win, "expected_total_days_if_not_prepaid": exp_days,
                "rolls_into_flex_inr": round(max(0.0, base_amt - (repaid_win or 0)), 2) if repaid_win is not None else None,
                "product": "Bridge working-capital loan: no processing fee, interest only for the days used",
                "fee_note": "Processing fee waived by the lender for crunch bridges (simulated lender terms); "
                            f"at most one bridge per {BRIDGE_MIN_GAP_DAYS} days.",
                "headline": ((f"Bridge ₹{amount:,} for the crunch" + (f" (up to ₹{upper:,} if sales stay slow)" if upper > amount else ""))
                             if amount else f"No loan needed: your expected sales cover the payments. Standby bridge up to ₹{upper:,} if sales stay slow")
                            + (f": about ₹{repaid_win:,.0f} is repaid from your sales by {window_end.isoformat()}; the rest "
                               f"continues on Flex-EDI (~{exp_days} days in total) unless you prepay, free. No fee."
                               if repaid_win is not None and exp_days else
                               f": window to {window_end.isoformat()} ({window_days} days), no fee, repay early free."),
                "repayment": (f"{flex_pct:g}% of each day's sales is deducted (no sales, no deduction); repay the rest any "
                              f"time free. Any balance on {window_end.isoformat()} continues on Flex-EDI at the same "
                              f"{apr}% with no fee."),
            }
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
            "soundbox_voice_hi": (f"नमस्ते! अगले कुछ दिनों में आपको लगभग {(amount or upper):,} रुपये की ज़रूरत पड़ सकती है। Paytm ऐप में "
                                  f"पहले से मंज़ूर लोन देखें। बिक्री नहीं तो कटौती नहीं।") if nudge_consent and not capped else None,
            "opt_out": "Reply STOP in the app or say 'band karo' to the Soundbox; withdraw CREDIT_OFFER_NUDGE consent any time.",
            "frequency_cap": f"≤ 1 nudge per {NUDGE_CAP_DAYS} days",
        }
    blocking = [r for r in reasons if r not in ("NO_NUDGE_CONSENT_PUSH_AND_VOICE_SUPPRESSED", "FREQUENCY_CAP")]  # these only mute push/voice
    return {"show_offer": not blocking, "suppressed_reasons": reasons, "offer": offer, "delivery": delivery,
            "min_lead_days": MIN_LEAD_DAYS}
