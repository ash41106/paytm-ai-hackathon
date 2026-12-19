"""Deterministic 90-day Soundbox / UPI telemetry generator for the 4 demo personas.

Every persona uses a fixed seed, so a demo always reproduces the same numbers.
A transaction is (ts, payer, payee, amount, kind):
kind = 'inflow' (customer -> merchant), 'outflow' (merchant -> someone) or 'p2p' (third party <-> third party).
"""
from __future__ import annotations

from datetime import datetime, timedelta, date
import os
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd

DAYS = 90


def today() -> date:
    """The app's "today". PULSE_DEMO_DATE=YYYY-MM-DD pins it so demo numbers and dates stay fixed; default: system date."""
    pinned = os.environ.get("PULSE_DEMO_DATE")
    return date.fromisoformat(pinned) if pinned else date.today()


def now_utc():
    """The app's "now": with PULSE_DEMO_DATE set, the pinned date combined with the real time of day (so ordering,
    lockouts and TTLs still work); otherwise the system clock. Every engine and the DB use this, not the wall clock."""
    from datetime import datetime, timezone
    real = datetime.now(timezone.utc)
    pinned = os.environ.get("PULSE_DEMO_DATE")
    if not pinned:
        return real
    d = date.fromisoformat(pinned)
    return real.replace(year=d.year, month=d.month, day=d.day)


# The window ends yesterday so the charts look current; the seeded values do not depend on the date.
END_DATE: date = today() - timedelta(days=1)
START_DATE: date = END_DATE - timedelta(days=DAYS - 1)

PERSONAS: dict[str, dict[str, Any]] = {
    "kirana_ramesh": {
        "id": "kirana_ramesh", "type": "merchant", "name": "Ramesh Kumar",
        "business": "Ramesh Kirana & General Store", "city": "Gurugram, Haryana",
        "category": "Kirana / Grocery", "upi": "ramesh.kirana@paytm",
        "pan": "ABRPK4521F", "mobile": "+919876543210", "soundbox_id": "SBX-GGN-004512",
        "tagline": "Healthy Micro-Merchant",
    },
    "electronics_priya": {
        "id": "electronics_priya", "type": "merchant", "name": "Priya Sharma",
        "business": "Priya Electronics & Mobiles", "city": "Jaipur, Rajasthan",
        "category": "Consumer Electronics", "upi": "priya.electronics@paytm",
        "pan": "BQSPS7788K", "mobile": "+919812345670", "soundbox_id": "SBX-JPR-118204",
        "tagline": "Seasonal Merchant",
    },
    "fraud_vikram": {
        "id": "fraud_vikram", "type": "merchant", "name": "Vikram Malhotra",
        "business": "VM Traders & Enterprises", "city": "Noida, Uttar Pradesh",
        "category": "General Trading", "upi": "vm.traders@paytm",
        "pan": "CXVPM9034L", "mobile": "+919990011223", "soundbox_id": "SBX-NOI-771930",
        "tagline": "General trading merchant",
    },
    "consumer_arjun": {
        "id": "consumer_arjun", "type": "consumer", "name": "Arjun Mehta",
        "business": None, "city": "Bengaluru, Karnataka", "category": "Salaried Consumer",
        "upi": "arjun.mehta@paytm", "pan": "DKLPM3310Q", "mobile": "+919845098450",
        "soundbox_id": None, "tagline": "Moment-of-Need Consumer",
        "wallet_balance": 4800,
        # biller -> due day of month (the generator pays each bill before its due date)
        "bill_due_days": {"landlord.rent@okicici": 5, "bescom.bill@paytm": 10, "airtel.postpaid@paytm": 8},
    },
}

PSPS = ["ybl", "okaxis", "oksbi", "paytm", "okhdfcbank", "ibl"]


def _ts(day: int, hour: int, minute: int) -> datetime:
    d = START_DATE + timedelta(days=day)
    return datetime(d.year, d.month, d.day, hour, minute)


def _peak_hour(rng: np.random.Generator) -> int:
    """Kirana footfall: morning peak 8-11 AM and evening peak 6-9 PM."""
    r = rng.random()
    if r < 0.42:
        return int(rng.integers(8, 11))
    if r < 0.86:
        return int(rng.integers(18, 21))
    return int(rng.choice([7, 11, 12, 13, 14, 15, 16, 17, 21]))


def _gen_ramesh() -> pd.DataFrame:
    rng = np.random.default_rng(101)
    me = PERSONAS["kirana_ramesh"]["upi"]
    regulars = [f"cust{i:03d}.{rng.choice(PSPS)}@{rng.choice(PSPS)}" for i in range(140)]
    w = 1 / np.arange(1, 141) ** 0.35
    w /= w.sum()
    dow = [1.0, 0.95, 0.95, 1.0, 1.05, 1.18, 1.12]
    closed = {23, 61}  # two Diwali-week / family closure days -> 88/90 active days
    rows: list[tuple] = []
    walk = 0
    for d in range(DAYS):
        if d in closed:
            continue
        wd = (START_DATE + timedelta(days=d)).weekday()
        target = 5290 * dow[wd] * rng.normal(1, 0.07)
        total = 0.0
        while total < target:
            amt = int(rng.triangular(80, 170, 450))
            if rng.random() < 0.74:
                payer = regulars[rng.choice(140, p=w)]
            else:
                walk += 1
                payer = f"walkin{walk:05d}@{rng.choice(PSPS)}"
            rows.append((_ts(d, _peak_hour(rng), int(rng.integers(0, 60))), payer, me, float(amt), "inflow"))
            total += amt
        if wd == 0:  # Monday wholesale restock -> genuine supplier outflow, never paid back
            rows.append((_ts(d, 14, 5), me, "metro.wholesale@hdfcbank", float(round(rng.uniform(18000, 24000), -2)), "outflow"))
        if wd == 3:
            rows.append((_ts(d, 15, 30), me, "gupta.distributors@icici", float(round(rng.uniform(7000, 11000), -2)), "outflow"))
    return pd.DataFrame(rows, columns=["ts", "payer", "payee", "amount", "kind"])


def _gen_priya() -> pd.DataFrame:
    rng = np.random.default_rng(202)
    me = PERSONAS["electronics_priya"]["upi"]
    season = np.ones(DAYS)
    season[25:33] = np.linspace(1.0, 2.2, 8)          # pre-festival ramp
    season[33:50] = 2.2                                  # festive spike (2.2x)
    season[50:58] = np.linspace(2.2, 0.6, 8)
    season[58:] = 0.6                                    # post-festive off-weeks (-40%)
    daily = season * rng.lognormal(0, 0.45, DAYS)
    slow = rng.random(DAYS) < 0.27                       # weekday lull days with a few accessory sales
    daily[slow] *= rng.uniform(0.07, 0.14, slow.sum())
    daily = daily / daily.sum() * 840000                  # ~2.8L / month
    daily = np.maximum(daily, 420)
    regulars = [f"buyer{i:03d}@{rng.choice(PSPS)}" for i in range(260)]
    rows: list[tuple] = []
    walk = 0
    for d in range(DAYS):
        remaining = float(daily[d])
        while remaining > 1:
            r = rng.random()
            if r < 0.6:
                t = rng.uniform(300, 1500)
            elif r < 0.9:
                t = rng.uniform(2000, 8000)
            else:
                t = rng.uniform(10000, 25000)
            amt = float(int(min(t, remaining) if remaining > 300 else remaining))
            if amt < 1:
                break
            if rng.random() < 0.46:
                payer = regulars[int(rng.integers(0, 260))]
            else:
                walk += 1
                payer = f"cust{walk:05d}@{rng.choice(PSPS)}"
            rows.append((_ts(d, int(rng.integers(11, 21)), int(rng.integers(0, 60))), payer, me, amt, "inflow"))
            remaining -= amt
        if (START_DATE + timedelta(days=d)).weekday() == 1:
            rows.append((_ts(d, 16, 0), me, "redington.dist@axisbank", float(round(daily[max(0, d - 6):d + 1].sum() * 0.55, -2)), "outflow"))
    return pd.DataFrame(rows, columns=["ts", "payer", "payee", "amount", "kind"])


COLLUDERS = ["rk.enterprises@ybl", "shivam.traders@okaxis", "ajay.mart@oksbi",
             "lucky.agency@ibl", "neha.supplies@okhdfcbank"]


def _gen_vikram() -> pd.DataFrame:
    rng = np.random.default_rng(303)
    me = PERSONAS["fraud_vikram"]["upi"]
    rows: list[tuple] = []
    loop_target = 960000 * 0.58
    legit_target = 960000 * 0.42
    # Closed loop: a colluder pays round figures, Vikram returns it within 24h (to the same or the next colluder).
    total = 0.0
    while total < loop_target:
        d = int(rng.integers(0, DAYS))
        amt = float(rng.choice([5000, 10000, 10000, 5000, 20000]))
        i = int(rng.integers(0, 5))
        h = int(rng.integers(0, 24))
        rows.append((_ts(d, h, int(rng.integers(0, 60))), COLLUDERS[i], me, amt, "inflow"))
        back_to = COLLUDERS[i] if rng.random() < 0.5 else COLLUDERS[(i + 1) % 5]
        back_ts = _ts(d, h, 0) + timedelta(hours=int(rng.integers(2, 22)))
        rows.append((back_ts, me, back_to, amt, "outflow"))
        # colluders rotate cash among themselves to refill the next round-trip
        if rng.random() < 0.5:
            rows.append((back_ts + timedelta(hours=1), back_to, COLLUDERS[(i + 2) % 5], amt, "p2p"))
        total += amt
    # A thin layer of real small-ticket sales for camouflage
    total = 0.0
    walk = 0
    while total < legit_target:
        d = int(rng.integers(0, DAYS))
        amt = float(int(rng.uniform(150, 2400)))
        walk += 1
        payer = f"shopper{walk % 160:03d}@{PSPS[walk % 6]}"
        rows.append((_ts(d, int(rng.integers(9, 22)), int(rng.integers(0, 60))), payer, me, amt, "inflow"))
        total += amt
    return pd.DataFrame(rows, columns=["ts", "payer", "payee", "amount", "kind"]).sort_values("ts").reset_index(drop=True)


def _gen_arjun() -> pd.DataFrame:
    rng = np.random.default_rng(404)
    me = PERSONAS["consumer_arjun"]["upi"]
    rows: list[tuple] = []
    for d in range(DAYS):
        day = START_DATE + timedelta(days=d)
        if day.day == 1:
            rows.append((_ts(d, 9, 0), "acme.payroll@hdfcbank", me, 55000.0, "inflow"))
        if day.day == 3:
            rows.append((_ts(d, 10, 0), me, "landlord.rent@okicici", 18000.0, "outflow"))
        if day.day == 5:
            rows.append((_ts(d, 19, 0), me, "bescom.bill@paytm", float(int(rng.uniform(1400, 2200))), "outflow"))
            rows.append((_ts(d, 19, 5), me, "airtel.postpaid@paytm", 599.0, "outflow"))
        if day.day == 7:
            rows.append((_ts(d, 11, 0), me, "sip.mutualfund@hdfcbank", 5000.0, "outflow"))
        for _ in range(int(rng.integers(0, 3))):
            rows.append((_ts(d, int(rng.integers(8, 23)), int(rng.integers(0, 60))), me,
                         f"store{int(rng.integers(0, 80)):02d}@{rng.choice(PSPS)}", float(int(rng.uniform(60, 600))), "outflow"))
    return pd.DataFrame(rows, columns=["ts", "payer", "payee", "amount", "kind"])


_GENERATORS = {
    "kirana_ramesh": _gen_ramesh,
    "electronics_priya": _gen_priya,
    "fraud_vikram": _gen_vikram,
    "consumer_arjun": _gen_arjun,
}


@lru_cache(maxsize=512)
def get_transactions(persona_id: str) -> pd.DataFrame:
    if persona_id not in _GENERATORS:
        raise KeyError(persona_id)
    df = _GENERATORS[persona_id]()
    df["ts"] = pd.to_datetime(df["ts"])
    return df.sort_values("ts").reset_index(drop=True)


# ---------- self-serve merchants (signed up in the app) ----------
# In production the 90-day history comes from the Paytm Soundbox settlement ledger (on-us data, after consent).
# This sandbox feed stands in for that ledger: a deterministic history shaped by the merchant's category and the
# sales band they declared, so every engine runs end to end for a real sign-up. It is labelled as a sandbox feed.
CATEGORY_SHAPES: dict[str, dict[str, Any]] = {
    "kirana":      {"label": "Kirana / Grocery", "ticket": (60, 160, 450), "dow": [1.0, .95, .95, 1.0, 1.05, 1.18, 1.12], "repeat": .74, "noise": .08},
    "food":        {"label": "Food / Restaurant / Tea stall", "ticket": (30, 90, 400), "dow": [.9, .9, .95, 1.0, 1.1, 1.3, 1.25], "repeat": .6, "noise": .12},
    "pharmacy":    {"label": "Medical / Pharmacy", "ticket": (80, 250, 1200), "dow": [1.05, 1.0, 1.0, 1.0, 1.0, 1.0, .9], "repeat": .7, "noise": .07},
    "clothing":    {"label": "Clothing / Footwear", "ticket": (300, 800, 3000), "dow": [.8, .8, .85, .9, 1.05, 1.4, 1.5], "repeat": .4, "noise": .2},
    "electronics": {"label": "Mobile / Electronics", "ticket": (200, 900, 9000), "dow": [.85, .85, .9, .95, 1.05, 1.3, 1.3], "repeat": .35, "noise": .25},
    "services":    {"label": "Services / Salon / Repair", "ticket": (100, 300, 1500), "dow": [.9, .95, .95, 1.0, 1.05, 1.25, 1.2], "repeat": .55, "noise": .15},
    "other":       {"label": "Other shop", "ticket": (80, 250, 1500), "dow": [1, 1, 1, 1, 1.05, 1.15, 1.1], "repeat": .55, "noise": .12},
}


def _seed(merchant_id: str) -> int:
    import hashlib
    return int(hashlib.sha256(merchant_id.encode()).hexdigest()[:8], 16)


def _gen_selfserve(merchant_id: str) -> pd.DataFrame:
    p = PERSONAS[merchant_id]
    shape = CATEGORY_SHAPES.get(p.get("category_key", "other"), CATEGORY_SHAPES["other"])
    rng = np.random.default_rng(_seed(merchant_id))
    me = p["upi"]
    daily = float(p["monthly_sales"]) / 30.0
    lo, mode, hi = shape["ticket"]
    regulars = [f"cust{i:03d}.{merchant_id[-4:]}@{rng.choice(PSPS)}" for i in range(120)]
    w = 1 / np.arange(1, 121) ** 0.35
    w /= w.sum()
    closed = set(int(x) for x in rng.choice(DAYS, size=int(rng.integers(1, 5)), replace=False))
    rows: list[tuple] = []
    walk = 0
    for d in range(DAYS):
        if d in closed:
            continue
        wd = (START_DATE + timedelta(days=d)).weekday()
        target = daily * shape["dow"][wd] * max(0.2, rng.normal(1, shape["noise"]))
        total = 0.0
        while total < target:
            amt = int(rng.triangular(lo, mode, hi))
            if rng.random() < shape["repeat"]:
                payer = regulars[rng.choice(120, p=w)]
            else:
                walk += 1
                payer = f"walkin{walk:05d}@{rng.choice(PSPS)}"
            rows.append((_ts(d, _peak_hour(rng), int(rng.integers(0, 60))), payer, me, float(amt), "inflow"))
            total += amt
        if wd == 0:  # weekly restock from a supplier
            rows.append((_ts(d, 14, 5), me, "wholesale.supplier@hdfcbank", float(round(daily * 7 * rng.uniform(0.45, 0.6), -2)), "outflow"))
    return pd.DataFrame(rows, columns=["ts", "payer", "payee", "amount", "kind"])


def register_merchant(merchant_id: str, profile: dict[str, Any]) -> None:
    """Make a signed-up merchant visible to every engine (called at onboarding and again at startup)."""
    shape = CATEGORY_SHAPES.get(profile.get("category_key", "other"), CATEGORY_SHAPES["other"])
    PERSONAS[merchant_id] = {
        "id": merchant_id, "type": "merchant", "tagline": "Paytm merchant", "pan": None,
        "category": shape["label"], **profile,
    }
    _GENERATORS[merchant_id] = lambda mid=merchant_id: _gen_selfserve(mid)
    get_transactions.cache_clear()


def bill_ledger(persona_id: str) -> pd.DataFrame:
    """Recurring bills of a consumer persona: biller, amount, due_date and paid_date (from the UPI debits)."""
    due_days: dict[str, int] = PERSONAS[persona_id].get("bill_due_days", {})
    df = get_transactions(persona_id)
    me = PERSONAS[persona_id]["upi"]
    paid = df[(df["payer"] == me) & (df["payee"].isin(list(due_days)))]
    rows = []
    for ts, payee, amt in zip(paid["ts"], paid["payee"], paid["amount"]):
        d = ts.date()
        rows.append((payee, float(amt), d.replace(day=due_days[payee]), d))
    return pd.DataFrame(rows, columns=["biller", "amount", "due_date", "paid_date"])


def daily_settlements(persona_id: str) -> pd.Series:
    """Daily UPI inflow total (what lands in the Soundbox settlement account), 90 points."""
    df = get_transactions(persona_id)
    upi = PERSONAS[persona_id]["upi"]
    inflow = df[df["payee"] == upi]
    s = inflow.groupby(inflow["ts"].dt.date)["amount"].sum()
    idx = [START_DATE + timedelta(days=i) for i in range(DAYS)]
    return s.reindex(idx, fill_value=0.0)
