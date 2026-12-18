"""Explainable PulseCredit scorecard (300-900) with reason codes and a counterfactual limit-boost advisor.

The model is trained at startup on synthetic Indian MSME profiles. XGBoost is used when installed, and its
exact TreeSHAP contributions (pred_contribs) become score points. Without XGBoost, sklearn
GradientBoosting is used with occlusion attributions plus an explicit "interaction residual" row,
so the points still add up to the score.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

FEATURES = ["repeat_customer_ratio", "active_days_ratio", "cashflow_volatility_index", "ticket_cv",
            "peak_hour_consistency", "monthly_gmv_lakh", "reciprocity_ratio", "round_amount_ratio",
            "payer_concentration_index"]

BASE_SCORE = 660          # score of the "average" profile (model expected value)
PDO_FACTOR = 22.5 / math.log(2)  # 22.5 points to double the odds of repayment
CUTOFF = 600

try:
    import xgboost as xgb  # noqa: F401
    HAVE_XGB = True
except Exception:  # pragma: no cover - fallback path
    HAVE_XGB = False


def _synthetic(n: int = 6000, seed: int = 7) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    fraud = rng.random(n) < 0.08
    X = np.column_stack([
        rng.beta(4, 3, n),
        np.clip(rng.beta(12, 1.5, n), 0.3, 1.0),
        rng.lognormal(math.log(0.45), 0.5, n),
        rng.lognormal(math.log(0.7), 0.4, n),
        rng.beta(6, 4, n),
        rng.lognormal(math.log(1.5), 0.7, n),
        np.where(fraud, rng.uniform(0.3, 0.75, n), rng.beta(1, 40, n)),
        np.where(fraud, rng.uniform(0.1, 0.6, n), rng.beta(1, 30, n)),
        np.where(fraud, rng.uniform(0.35, 0.85, n), rng.beta(2, 12, n)),
    ])
    r, a, v, tcv, pk, g, rc, rd, cc = X.T
    logit = (-2.4 - 1.2 * (r - 0.55) - 5.0 * (a - 0.9) + 0.5 * (v - 0.45) + 0.15 * (tcv - 0.7)
             - 1.2 * (pk - 0.6) - 0.35 * np.log(g / 1.5) + 5.5 * rc + 2.0 * rd + 1.5 * (cc - 0.15))
    y = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    return X, y


class Scorecard:
    def __init__(self) -> None:
        X, y = _synthetic()
        self.mean_profile = X.mean(axis=0)
        if HAVE_XGB:
            import xgboost as xgb
            self.model = xgb.XGBClassifier(n_estimators=250, max_depth=3, learning_rate=0.05, subsample=0.9,
                                           monotone_constraints=(-1, -1, 1, 1, -1, -1, 1, 1, 1), random_state=7,
                                           eval_metric="logloss", n_jobs=1)
            self.model.fit(X, y)
            self.version = "pulsecredit-xgb-treeshap-v1.3"
        else:
            from sklearn.ensemble import GradientBoostingClassifier
            self.model = GradientBoostingClassifier(n_estimators=200, max_depth=3, learning_rate=0.05, random_state=7)
            self.model.fit(X, y)
            self.version = "pulsecredit-gbc-occlusion-v1.3"
        from sklearn.metrics import roc_auc_score
        self.train_auc = round(float(roc_auc_score(y, self._pd(X))), 4)
        self.expected_margin = float(np.mean(self._margin(X)))

    # ---- raw model outputs ----
    def _pd(self, X: np.ndarray) -> np.ndarray:
        return self.model.predict_proba(X)[:, 1]

    def _margin(self, X: np.ndarray) -> np.ndarray:
        p = np.clip(self._pd(X), 1e-6, 1 - 1e-6)
        return np.log(p / (1 - p))

    def _contribs(self, x: np.ndarray) -> tuple[np.ndarray, float]:
        """Per-feature log-odds contributions vs the expected value, plus any residual."""
        if HAVE_XGB:
            import xgboost as xgb
            c = self.model.get_booster().predict(xgb.DMatrix(x.reshape(1, -1)), pred_contribs=True)[0]
            feats, bias = c[:-1], c[-1]
            margin = float(self._margin(x.reshape(1, -1))[0])
            return feats, margin - bias - float(feats.sum()) + (bias - self.expected_margin)
        margin = float(self._margin(x.reshape(1, -1))[0])
        feats = np.zeros(len(FEATURES))
        for i in range(len(FEATURES)):
            z = x.copy()
            z[i] = self.mean_profile[i]
            feats[i] = margin - float(self._margin(z.reshape(1, -1))[0])
        return feats, (margin - self.expected_margin) - float(feats.sum())

    def score_vector(self, x: np.ndarray) -> int:
        m = float(self._margin(x.reshape(1, -1))[0])
        return int(np.clip(round(BASE_SCORE - PDO_FACTOR * (m - self.expected_margin)), 300, 900))

    # ---- public API ----
    def evaluate(self, feats: dict[str, float], fraud: dict[str, Any]) -> dict[str, Any]:
        x = to_vector(feats, fraud)
        pd_ = float(self._pd(x.reshape(1, -1))[0])
        contribs, residual = self._contribs(x)
        raw_score = BASE_SCORE - PDO_FACTOR * (float(contribs.sum()) + residual)
        score = int(np.clip(round(raw_score), 300, 900))
        pts = [-PDO_FACTOR * c for c in contribs]
        reasons = []
        for i, name in enumerate(FEATURES):
            p = int(round(pts[i]))
            if p == 0:
                continue
            reasons.append({"feature": name, "points": p, "value": round(float(x[i]), 4),
                            "label": _label(name, float(x[i]), feats),
                            "text": f"{'+' if p > 0 else ''}{p} pts: {_label(name, float(x[i]), feats)}"})
        reasons.sort(key=lambda r: -abs(r["points"]))
        other = score - BASE_SCORE - sum(r["points"] for r in reasons)  # rounding, interactions, clipping
        if other:
            reasons.append({"feature": "interaction_residual", "points": int(other), "value": None,
                            "label": "Feature interaction & rounding effects",
                            "text": f"{'+' if other > 0 else ''}{int(other)} pts: Feature interaction & rounding effects"})
        return {"score": score, "base_score": BASE_SCORE, "probability_of_default": round(pd_, 4),
                "reason_codes": reasons, "model_version": self.version, "train_auc": self.train_auc,
                "explainer": "XGBoost TreeSHAP (exact, additive)" if HAVE_XGB else "Occlusion attribution + residual"}


def to_vector(feats: dict[str, float], fraud: dict[str, Any]) -> np.ndarray:
    return np.array([
        feats["repeat_customer_ratio"], feats["active_days_ratio"], feats["cashflow_volatility_index"],
        feats["ticket_cv"], feats["peak_hour_consistency"], feats["monthly_gmv"] / 1e5,
        fraud["reciprocity_ratio"], fraud["round_amount_ratio"], fraud["payer_concentration_index"],
    ], dtype=float)


def _label(name: str, v: float, feats: dict[str, float]) -> str:
    return {
        "repeat_customer_ratio": f"{v * 100:.0f}% Repeat UPI Customers",
        "active_days_ratio": f"{feats['active_days']}/90 Active Soundbox Days",
        "cashflow_volatility_index": f"Daily Cash-Flow Volatility Index {v:.2f}",
        "ticket_cv": f"Ticket-Size Variability (CV {v:.2f})",
        "peak_hour_consistency": f"{v * 100:.0f}% of Sales in Consistent Peak Hours",
        "monthly_gmv_lakh": f"₹{v:.2f}L Monthly UPI GMV",
        "reciprocity_ratio": (f"{v * 100:.0f}% Circular-Trade Reciprocity Detected" if v > 0.05
                              else "No Circular-Trade Reciprocity"),
        "round_amount_ratio": (f"{v * 100:.0f}% Round-Figure (₹1K/₹5K) Collections" if v > 0.05
                               else "Organic (non-round) Ticket Amounts"),
        "payer_concentration_index": f"Top-5 Payers = {v * 100:.0f}% of GMV",
    }[name]


# ---------------- Limit & pricing policy ----------------
def limit_for(score: int, monthly_gmv: float, fraud_flagged: bool) -> int:
    if fraud_flagged or score < CUTOFF:
        return 0
    mult = 0.36 if score >= 750 else 0.32 if score >= 720 else 0.28 if score >= 680 else 0.24 if score >= 640 else 0.20
    return int(min(500000, round(monthly_gmv * mult / 5000) * 5000))


def apr_for(score: int) -> float:
    return round(float(np.clip(30 - (score - 600) * 0.04, 18, 32)), 2)


# ---------------- Counterfactual limit-boost advisor ----------------
_CF = [
    ("repeat_customer_ratio", lambda v: min(0.9, v + 0.15),
     lambda v0, v1: f"Raise repeat UPI customers from {v0 * 100:.0f}% to {v1 * 100:.0f}% (loyalty cashback via Soundbox) for 14 more days"),
    ("active_days_ratio", lambda v: 1.0,
     lambda v0, v1: f"Keep the Soundbox active all 30 days for the next month (now {v0 * 100:.0f}% of days)"),
    ("cashflow_volatility_index", lambda v: v * 0.7,
     lambda v0, v1: f"Smooth daily collections: cut volatility index from {v0:.2f} to {v1:.2f} (route all off-season sales via Paytm QR)"),
    ("peak_hour_consistency", lambda v: min(0.95, v + 0.1),
     lambda v0, v1: f"Concentrate sales in regular trading hours ({v0 * 100:.0f}% → {v1 * 100:.0f}%)"),
    ("monthly_gmv_lakh", lambda v: v * 1.15,
     lambda v0, v1: f"Grow monthly UPI GMV 15% (₹{v0:.2f}L → ₹{v1:.2f}L) by moving cash sales to QR"),
    ("reciprocity_ratio", lambda v: 0.0,
     lambda v0, v1: f"Stop round-trip transfers with collusive handles ({v0 * 100:.0f}% reciprocity → 0%) for 90 days"),
    ("round_amount_ratio", lambda v: 0.02,
     lambda v0, v1: f"Stop round-figure ₹5K/₹10K self-transfers ({v0 * 100:.0f}% → 2%)"),
    ("payer_concentration_index", lambda v: min(v, 0.15),
     lambda v0, v1: f"Diversify customer base: top-5 payers {v0 * 100:.0f}% → {v1 * 100:.0f}% of GMV"),
]


def counterfactuals(sc: Scorecard, feats: dict[str, float], fraud: dict[str, Any], score: int, limit: int) -> list[dict[str, Any]]:
    x = to_vector(feats, fraud)
    tips = []
    for name, fn, text in _CF:
        i = FEATURES.index(name)
        v0 = float(x[i])
        v1 = float(fn(v0))
        if abs(v1 - v0) < 1e-6:
            continue
        z = x.copy()
        z[i] = v1
        new_score = sc.score_vector(z)
        flagged = fraud["is_fraud_flagged"] and name not in ("reciprocity_ratio",)
        new_limit = limit_for(new_score, z[5] * 1e5, flagged)
        d_score = new_score - score
        if d_score <= 0:
            continue
        tips.append({
            "feature": name, "action": text(v0, v1), "score_delta": d_score, "new_score": new_score,
            "limit_delta_inr": max(0, new_limit - limit), "apr_delta_pct": round(apr_for(new_score) - apr_for(score), 1),
            "text": f"{text(v0, v1)} to unlock +{d_score} pts"
                    + (f", +₹{new_limit - limit:,} higher limit" if new_limit > limit else "")
                    + (f" and {apr_for(new_score) - apr_for(score):+.1f}% APR" if abs(apr_for(new_score) - apr_for(score)) >= 0.05 else ""),
        })
    tips.sort(key=lambda t: (-t["limit_delta_inr"], -t["score_delta"]))
    return tips[:4]


_SC: Scorecard | None = None


def get_scorecard() -> Scorecard:
    global _SC
    if _SC is None:
        _SC = Scorecard()
    return _SC
