"""Explainable PulseCredit scorecard (300-900) with reason codes and a counterfactual limit-boost advisor.

The model is trained at startup on synthetic Indian MSME profiles. XGBoost is used when installed, and its
exact TreeSHAP contributions (pred_contribs) become score points. Without XGBoost, sklearn
GradientBoosting is used with occlusion attributions plus an explicit "interaction residual" row,
so the points still add up to the score.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

FEATURES = ["repeat_sales_share", "active_days_ratio", "cashflow_volatility_index", "ticket_cv",
            "trading_hours_consistency", "monthly_gmv_lakh", "reciprocity_ratio", "round_amount_ratio",
            "payer_concentration_index"]

TARGET_PD_AT_CUTOFF = 0.12  # the cut-off score is calibrated to this probability of default
PDO_FACTOR = 40 / math.log(2)  # 40 points to double the odds of repayment
SCORE_MIN, SCORE_MAX = 300, 900


@dataclass(frozen=True)
class CreditPolicy:
    """Underwriting policy in one place (all amounts in INR).

    - cutoff: minimum score for any approval.
    - limit_bands: (min score, share of monthly GMV) from best to worst; the limit is rounded DOWN to
      `limit_step`, so it never exceeds the band's share of GMV, and is capped at `max_limit`.
    - min_loan: smallest ticket worth disbursing; below it the merchant is DECLINED_LOW_GMV.
    - thin-file rule: fewer than `min_active_days` active days, `min_txns` transactions or
      `min_monthly_gmv` monthly GMV in the 90-day window gives DECLINED_THIN_FILE.
    - APR: 30% at the cut-off, falling 0.04 pp per point, floored at 18%.
    - flex_volatility: daily volatility index above which the offer is Flex-EDI.
    """
    cutoff: int = 600
    limit_bands: tuple[tuple[int, float], ...] = ((750, 0.38), (720, 0.32), (680, 0.28), (640, 0.24), (600, 0.20))
    limit_step: int = 5000
    max_limit: int = 500_000
    min_loan: int = 10_000
    min_active_days: int = 30
    min_txns: int = 60
    min_monthly_gmv: float = 15_000.0
    apr_at_cutoff: float = 30.0
    apr_slope: float = 0.04
    apr_floor: float = 18.0
    flex_volatility: float = 0.6


POLICY = CreditPolicy()
PD_CALIBRATION_MULT = 2.5   # shared with unit_economics (base case) until live vintages exist
CUTOFF = POLICY.cutoff
REVIEW_PATH = "90 days of organic customer collections on your Soundbox triggers a fresh review."

try:
    import xgboost as xgb  # noqa: F401
    HAVE_XGB = True
except Exception:  # pragma: no cover - fallback path
    HAVE_XGB = False


_INTERCEPT, _RC_SLOPE, _RD_SLOPE, _CC_SLOPE = -3.2, 14.0, 8.0, 4.0


def _synthetic(n: int = 6000, seed: int = 7) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    fraud = rng.random(n) < 0.08
    X = np.column_stack([
        rng.beta(4, 3, n),
        np.clip(rng.beta(12, 1.5, n), 0.3, 1.0),
        rng.lognormal(math.log(0.45), 0.5, n),
        rng.lognormal(math.log(0.7), 0.4, n),
        0.55 + 0.43 * rng.beta(5, 3, n),  # trading-hours overlap: real range ~0.6-0.97
        rng.lognormal(math.log(1.5), 0.7, n),
        # genuine merchants still show some reciprocity (refunds, family P2P) and round amounts (rent, wholesale)
        np.where(fraud, rng.uniform(0.3, 0.75, n), rng.beta(2, 40, n)),
        np.where(fraud, rng.uniform(0.1, 0.6, n), rng.beta(2, 25, n)),
        np.where(fraud, rng.uniform(0.35, 0.85, n), rng.beta(2, 12, n)),
    ])
    r, a, v, tcv, pk, g, rc, rd, cc = X.T
    # Weights: cash-flow behaviour (repeat sales, active days, volatility) dominates; trading-hours regularity is a
    # weak secondary signal (0.4), as it only proxies how established the shop's routine is.
    logit = (_INTERCEPT - 2.0 * (r - 0.55) - 5.0 * (a - 0.9) + 1.0 * (v - 0.45) + 0.15 * (tcv - 0.7)
             - 0.4 * (pk - 0.8) - 0.35 * np.log(g / 1.5) 
             # integrity: a dead zone for organic levels, then a steep ramp (defence in depth behind the graph detector)
             + _RC_SLOPE * np.maximum(0, rc - 0.10) + _RD_SLOPE * np.maximum(0, rd - 0.12) + _CC_SLOPE * np.maximum(0, cc - 0.30))
    y = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    return X, y


class Scorecard:
    def __init__(self) -> None:
        X, y = _synthetic()
        self.mean_profile = X.mean(axis=0)
        if HAVE_XGB:
            import xgboost as xgb
            self.model = xgb.XGBClassifier(n_estimators=250, max_depth=3, learning_rate=0.05, subsample=0.9, min_child_weight=25, reg_lambda=10,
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
        # holdout AUC: the same model spec refit on 80% and scored on the unseen 20% (the demo model itself is unchanged)
        self.holdout_auc = self._holdout_auc(X, y)
        # Anchor: the model's own expected value (TreeSHAP bias) scores self.base_score, so feature rows sum to the score.
        self.expected_margin = self._shap_bias(X[:1]) if HAVE_XGB else float(np.mean(self._margin(X)))
        # Base score of the average applicant, set so that score == cutoff exactly at TARGET_PD_AT_CUTOFF:
        # cutoff = base - PDO * (logit(target) - expected)  =>  base = cutoff + PDO * (logit(target) - expected)
        t = TARGET_PD_AT_CUTOFF
        self.base_score = int(round(POLICY.cutoff + PDO_FACTOR * (math.log(t / (1 - t)) - self.expected_margin)))

    def _holdout_auc(self, X: np.ndarray, y: np.ndarray) -> float:
        from sklearn.base import clone
        from sklearn.metrics import roc_auc_score
        idx = np.random.default_rng(11).permutation(len(y))
        cut = int(0.8 * len(y))
        tr, te = idx[:cut], idx[cut:]
        m = clone(self.model)
        m.fit(X[tr], y[tr])
        return round(float(roc_auc_score(y[te], m.predict_proba(X[te])[:, 1])), 4)

    def model_card(self) -> dict[str, Any]:
        return {
            "model_version": self.version,
            "training_data": "SYNTHETIC: 6,000 simulated MSME cash-flow profiles with a known generating process "
                             "(not real borrower outcomes).",
            "metrics": {"train_auc_in_sample": self.train_auc, "holdout_auc_20pct": self.holdout_auc,
                        "label": "Both AUCs are measured on synthetic data; real discrimination is unknown until live vintages."},
            "pd_calibration": {"multiplier": PD_CALIBRATION_MULT,
                               "note": "Scorecard PDs are multiplied ×2.5 for pricing/loss planning until live vintages "
                                       "(same multiplier as the unit-economics base case)."},
            "intended_use": "Indicative eligibility and limit for Soundbox merchants, routed to partner NBFCs whose own "
                            "credit decision at KFS acceptance is final.",
            "not_for": "Consumer credit, collections prioritisation, or any decision without the lender's BRE.",
            "inputs": "12 UPI cash-flow features + 3 fraud-graph signals; bureau / KYC / AA are plug-in stubs in the demo.",
            "limitations": ["Synthetic training data", "No bureau data in the demo", "Monotone constraints are expert-set",
                            "Seasonality only from 90 days of history"],
            "fairness": "No protected attributes are used; proxies (city, category) to be tested for disparate impact.",
            "monitoring_plan": "Monthly PSI on each feature and the score, vintage default curves vs predicted PD, "
                               "reason-code stability; retrain when PSI > 0.25 or calibration drifts > 20%.",
        }

    def pd_at(self, score: float) -> float:
        """Model PD implied by a score on this scale."""
        m = self.expected_margin + (self.base_score - score) / PDO_FACTOR
        return 1 / (1 + math.exp(-m))

    def pd_bands(self) -> list[dict[str, Any]]:
        """Expected default rate at the floor of each limit band, plus the decline zone, for the Risk tab."""
        out = [{"band": f"{lo}+", "min_score": lo, "limit_share_pct": round(m * 100), "pd_at_floor_pct": round(self.pd_at(lo) * 100, 1)}
               for lo, m in POLICY.limit_bands]
        out.append({"band": f"< {POLICY.cutoff} (declined)", "min_score": SCORE_MIN, "limit_share_pct": 0,
                    "pd_at_floor_pct": None})
        return out

    def _shap_bias(self, x: np.ndarray) -> float:
        import xgboost as xgb
        return float(self.model.get_booster().predict(xgb.DMatrix(x), pred_contribs=True)[0][-1])

    # ---- raw model outputs ----
    def _pd(self, X: np.ndarray) -> np.ndarray:
        return self.model.predict_proba(X)[:, 1]

    def _margin(self, X: np.ndarray) -> np.ndarray:
        p = np.clip(self._pd(X), 1e-6, 1 - 1e-6)
        return np.log(p / (1 - p))

    def _contribs(self, x: np.ndarray) -> tuple[np.ndarray, float, str]:
        """Per-feature log-odds contributions, the non-feature remainder, and that remainder's label.

        XGBoost: TreeSHAP is exact, so the remainder is (SHAP bias - mean training margin), a constant
        calibration offset. Fallback: occlusion attributions, so the remainder holds feature interactions.
        """
        margin = float(self._margin(x.reshape(1, -1))[0])
        if HAVE_XGB:
            import xgboost as xgb
            c = self.model.get_booster().predict(xgb.DMatrix(x.reshape(1, -1)), pred_contribs=True)[0]
            feats = np.asarray(c[:-1], dtype=float)
            return feats, (margin - self.expected_margin) - float(feats.sum()), "Rounding"
        feats = np.zeros(len(FEATURES))
        for i in range(len(FEATURES)):
            z = x.copy()
            z[i] = self.mean_profile[i]
            feats[i] = margin - float(self._margin(z.reshape(1, -1))[0])
        return feats, (margin - self.expected_margin) - float(feats.sum()), "Feature interaction residual"

    def score_vector(self, x: np.ndarray) -> int:
        m = float(self._margin(x.reshape(1, -1))[0])
        return int(np.clip(round(self.base_score - PDO_FACTOR * (m - self.expected_margin)), SCORE_MIN, SCORE_MAX))

    # ---- public API ----
    def evaluate(self, feats: dict[str, float], fraud: dict[str, Any]) -> dict[str, Any]:
        x = to_vector(feats, fraud)
        pd_ = float(self._pd(x.reshape(1, -1))[0])
        contribs, remainder, remainder_label = self._contribs(x)
        unclipped = int(round(self.base_score - PDO_FACTOR * (float(contribs.sum()) + remainder)))
        score = int(np.clip(unclipped, SCORE_MIN, SCORE_MAX))
        reasons = []
        for i, name in enumerate(FEATURES):
            p = int(round(-PDO_FACTOR * contribs[i]))
            if p == 0:
                continue
            label = _label(name, float(x[i]), feats)
            reasons.append({"feature": name, "points": p, "value": round(float(x[i]), 4), "label": label,
                            "text": f"{p:+d} pts: {label}"})
        reasons.sort(key=lambda r: -abs(r["points"]))
        # remainder row absorbs the constant offset plus per-row rounding, so base + rows == unclipped score
        offset = unclipped - self.base_score - sum(r["points"] for r in reasons)
        if offset:
            lbl = remainder_label
            reasons.append({"feature": "calibration_offset", "points": int(offset), "value": None, "label": lbl,
                            "text": f"{int(offset):+d} pts: {lbl}"})
        if score != unclipped:
            lbl = f"Score {'floor' if score == SCORE_MIN else 'ceiling'} adjustment ({SCORE_MIN}-{SCORE_MAX} scale)"
            reasons.append({"feature": "score_clip", "points": score - unclipped, "value": None, "label": lbl,
                            "text": f"{score - unclipped:+d} pts: {lbl}"})
        return {"score": score, "base_score": self.base_score, "pd_bands": self.pd_bands(), "probability_of_default": round(pd_, 4),
                "reason_codes": reasons, "merchant_reason_codes": merchant_view(reasons), "model_version": self.version, "train_auc": self.train_auc,
                "holdout_auc": self.holdout_auc, "auc_label": "synthetic data (train in-sample / 20% holdout)",
                "pd_calibrated": round(min(0.99, pd_ * PD_CALIBRATION_MULT), 4), "pd_calibration_mult": PD_CALIBRATION_MULT,
                "explainer": "XGBoost TreeSHAP (exact, additive)" if HAVE_XGB else "Occlusion attribution + residual"}


INTEGRITY = ("reciprocity_ratio", "round_amount_ratio", "payer_concentration_index")


def merchant_view(reasons: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merchant-facing rows: cash-flow drivers first, then one merged "Clean transaction pattern" row when all
    integrity signals are non-negative, then rounding/clip. Sums are preserved (full detail stays in reason_codes)."""
    tech = [r for r in reasons if r["value"] is None]
    integ = [r for r in reasons if r["feature"] in INTEGRITY]
    cash = [r for r in reasons if r["value"] is not None and r["feature"] not in INTEGRITY]
    if integ and all(r["points"] >= 0 for r in integ):
        n = sum(r["points"] for r in integ)
        integ = [{"feature": "clean_pattern", "points": n, "value": None, "label": "Clean transaction pattern",
                  "text": f"{n:+d} pts: Clean transaction pattern"}] if n else []
    rows = cash + integ
    small = [r for r in rows if abs(r["points"]) < 3]
    if len(small) > 1:  # fold tiny rows into one so the merchant view stays readable (sum preserved)
        n = sum(r["points"] for r in small)
        rows = [r for r in rows if abs(r["points"]) >= 3]
        if n:
            rows.append({"feature": "other_factors", "points": n, "value": None, "label": "Other factors",
                         "text": f"{n:+d} pts: Other factors"})
    return rows + tech


def to_vector(feats: dict[str, float], fraud: dict[str, Any]) -> np.ndarray:
    """Model input vector. Any NaN/inf is replaced by a conservative value so it never reaches the model."""
    x = np.array([
        feats["repeat_sales_share"], feats["active_days_ratio"], feats["cashflow_volatility_index"],
        feats["ticket_cv"], feats["trading_hours_consistency"], feats["monthly_gmv"] / 1e5,
        fraud["reciprocity_ratio"], fraud["round_amount_ratio"], fraud["payer_concentration_index"],
    ], dtype=float)
    worst = np.array([0.0, 0.0, 3.0, 3.0, 0.0, 0.0, 1.0, 1.0, 1.0])
    return np.where(np.isfinite(x), x, worst)


def _label(name: str, v: float, feats: dict[str, float]) -> str:
    return {
        "repeat_sales_share": (f"{v * 100:.0f}% of sales from repeat customers "
                               f"({feats.get('repeat_customer_share', 0) * 100:.0f}% of customers came back)"),
        "active_days_ratio": f"{feats['active_days']}/90 Active Soundbox Days",
        "cashflow_volatility_index": f"Daily Cash-Flow Volatility Index {v:.2f}",
        "ticket_cv": f"Ticket-Size Variability (CV {v:.2f})",
        "trading_hours_consistency": f"Trading hours {v * 100:.0f}% consistent week to week",
        "monthly_gmv_lakh": f"₹{v:.2f}L Monthly UPI GMV",
        "reciprocity_ratio": (f"{v * 100:.0f}% Circular-Trade Reciprocity Detected" if v > 0.05
                              else "No Circular-Trade Reciprocity"),
        "round_amount_ratio": (f"{v * 100:.0f}% Round-Figure (₹1K/₹5K) Collections" if v > 0.05
                               else "Organic (non-round) Ticket Amounts"),
        "payer_concentration_index": f"Top-5 Payers = {v * 100:.0f}% of GMV",
    }[name]


# ---------------- Limit, pricing & decision policy ----------------
def limit_multiplier(score: int) -> float:
    return next((m for s, m in POLICY.limit_bands if score >= s), 0.0)


def limit_for(score: int, monthly_gmv: float, fraud_flagged: bool) -> int:
    """Band share of monthly GMV, rounded DOWN to the step; 0 if below the cut-off, flagged or under min_loan."""
    if fraud_flagged or score < POLICY.cutoff or not np.isfinite(monthly_gmv) or monthly_gmv <= 0:
        return 0
    raw = min(POLICY.max_limit, monthly_gmv * limit_multiplier(score))
    lim = int(math.floor(raw / POLICY.limit_step) * POLICY.limit_step)
    return lim if lim >= POLICY.min_loan else 0


def apr_for(score: int) -> float:
    return round(float(max(POLICY.apr_floor, POLICY.apr_at_cutoff - (score - POLICY.cutoff) * POLICY.apr_slope)), 2)


def thin_file_reasons(feats: dict[str, float]) -> list[str]:
    out = []
    if feats["active_days"] < POLICY.min_active_days:
        out.append(f"{feats['active_days']} active Soundbox days in 90 (need {POLICY.min_active_days})")
    if feats["txn_count_90d"] < POLICY.min_txns:
        out.append(f"{feats['txn_count_90d']} UPI collections in 90 days (need {POLICY.min_txns})")
    if not np.isfinite(feats["monthly_gmv"]) or feats["monthly_gmv"] < POLICY.min_monthly_gmv:
        out.append(f"₹{feats['monthly_gmv']:,.0f} monthly UPI GMV (need ₹{POLICY.min_monthly_gmv:,.0f})")
    return out


STARTER_MIN_HISTORY, STARTER_MAX_INR, STARTER_GMV_SHARE, STARTER_MIN_INR = 30, 15000, 0.10, 5000


def starter_limit(monthly_gmv: float) -> int:
    """Cohort-prior starter limit for a merchant with 30–89 days of history: 10% of monthly GMV, ₹5k–₹15k."""
    v = int(min(STARTER_MAX_INR, STARTER_GMV_SHARE * monthly_gmv) // 1000 * 1000)
    return v if v >= STARTER_MIN_INR else 0


def decide(feats: dict[str, float], fraud: dict[str, Any], score: int, bureau: dict | None = None,
           kyc: dict | None = None) -> dict[str, Any]:
    """Decision, limit, APR (None unless approved) and an honest rejection message consistent with the score.
    Bureau and KYC are plug-in inputs (stubs in the demo): a 90+ DPD / write-off or a PEP/sanctions hit declines."""
    bureau, kyc = bureau or {}, kyc or {}
    flagged = bool(fraud["is_fraud_flagged"])
    thin = thin_file_reasons(feats)
    hist = int(feats.get("history_days", 90))
    # 30–89 days of history: a cohort-prior STARTER limit instead of a full limit or an outright decline
    starter = STARTER_MIN_HISTORY <= hist < 90 and not flagged and not fraud.get("refer_for_review") \
        and starter_limit(feats["monthly_gmv"]) > 0
    if hist < STARTER_MIN_HISTORY and f"history" not in " ".join(thin):
        thin = thin + [f"{hist} days of Soundbox history (need {STARTER_MIN_HISTORY} for a starter limit, 90 for a full limit)"]
    bureau_bad = bool(bureau.get("dpd90_last_12m") or bureau.get("written_off"))
    kyc_bad = bool(kyc.get("pep") or kyc.get("sanctions_hit") or kyc.get("status") == "FAILED")
    limit = 0 if (flagged or thin or fraud.get("refer_for_review") or bureau_bad or kyc_bad) else limit_for(score, feats["monthly_gmv"], False)
    rejection = None
    if kyc_bad:
        decision = "DECLINED_KYC"
        rejection = {"title": "We could not complete identity checks", "summary": "Your KYC / screening check needs attention.",
                     "evidence": ["KYC / PEP / sanctions screening did not pass"],
                     "appeal": "Complete video-KYC again or contact the Grievance Redressal Officer."}
    elif bureau_bad:
        decision = "DECLINED_BUREAU"
        rejection = {"title": "Recent repayment issues on your credit report",
                     "summary": "A 90+ day overdue or written-off loan in the last 12 months was found on your credit report.",
                     "evidence": ["Credit bureau: 90+ DPD or write-off in the last 12 months"],
                     "appeal": "Clear the overdue account; we re-check automatically after 90 days. You may dispute the record with the bureau."}
    elif starter:
        decision = "APPROVED_STARTER"
        limit = starter_limit(feats["monthly_gmv"])
        thin = []
    elif flagged:
        decision = "REJECTED_FRAUD"
        rejection = {
            "title": "Application not approved: circular-trading risk",
            "summary": (f"{fraud['reciprocity_ratio'] * 100:.0f}% of your 90-day UPI volume comes from accounts that you pay back "
                        f"within 24 hours, and {fraud['round_amount_ratio'] * 100:.0f}% of collections are round-figure amounts. "
                        f"This does not reflect genuine sales, so lenders cannot extend credit on it."),
            "evidence": list(fraud.get("evidence", [])),
            "appeal": f"{REVIEW_PATH} Grievance Redressal Officer: gro@lender.example (demo placeholder)",
        }
    elif fraud.get("refer_for_review"):
        decision = "PENDING_REVIEW"
        rejection = {
            "title": "Your application is with a risk analyst",
            "summary": ("Some patterns in your UPI collections need a human check before any credit is offered. "
                        "This is not a rejection, and no offer can be accepted until the review is complete."),
            "evidence": list(fraud.get("evidence", [])),
            "appeal": ("A risk analyst reviews within 2 working days and you will be told the outcome and the specific "
                       "reason. You can share invoices or supplier bills to speed this up."),
        }
    elif thin:
        decision = "DECLINED_THIN_FILE"
        rejection = {
            "title": "Not enough Soundbox history yet",
            "summary": ("We need a little more UPI history before we can rely on a score. "
                        "This is not a judgement on your business."),
            "evidence": thin,
            "appeal": (f"Keep collecting on your Soundbox: once you have {POLICY.min_active_days}+ active days, "
                       f"{POLICY.min_txns}+ collections and ₹{POLICY.min_monthly_gmv:,.0f}+ monthly GMV, we re-check automatically."),
        }
    elif score < POLICY.cutoff:
        decision = "DECLINED_SCORE"
        rejection = {
            "title": "Not eligible right now",
            "summary": f"Your PulseCredit score {score} is below the {POLICY.cutoff} cut-off.",
            "evidence": [],
            "appeal": ("Re-apply after 90 days of steady daily Soundbox collections, more repeat customers and fewer "
                       "volatile weeks; we re-score your cash flow automatically every day."),
        }
    elif limit == 0:
        decision = "DECLINED_LOW_GMV"
        need = POLICY.min_loan / limit_multiplier(score)
        rejection = {
            "title": "Score qualifies, but sales are too small for a loan yet",
            "summary": (f"Your score {score} clears the {POLICY.cutoff} cut-off, but a {limit_multiplier(score) * 100:.0f}% share "
                        f"of ₹{feats['monthly_gmv']:,.0f} monthly GMV is below our ₹{POLICY.min_loan:,} minimum loan."),
            "evidence": [],
            "appeal": f"Once monthly UPI GMV reaches about ₹{math.ceil(need / 1000) * 1000:,.0f}, a limit unlocks automatically.",
        }
    else:
        decision = "APPROVED_FLEX_EDI" if feats["cashflow_volatility_index"] > POLICY.flex_volatility else "AUTO_APPROVED"
    approved = decision in ("AUTO_APPROVED", "APPROVED_FLEX_EDI", "APPROVED_STARTER")
    return {"decision": decision, "limit": limit if approved else 0, "apr": min(36.0, apr_for(score)) if approved else None,
            "rejection": rejection}


# ---------------- Counterfactual limit-boost advisor ----------------
MIN_TIP_POINTS = 8  # a tip that does not raise the limit must be worth at least this many points
WINDOW = 90


def _rolling(v: float, target: float, days: int) -> float:
    """90-day ratio after `days` new days at `target`, replacing the oldest days of the window at today's average."""
    return (v * (WINDOW - days) + target * days) / WINDOW


# (feature, new value from current value, action text, horizon in days). Fraud-signal features are never tips.
_CF: list[tuple[str, Any, Any, int]] = [
    ("repeat_sales_share", lambda v: min(0.9, v + 0.10),
     lambda v0, v1: f"Lift sales from repeat customers from {v0 * 100:.0f}% to {v1 * 100:.0f}% over the next 90 days "
                    f"(Soundbox loyalty cashback)", 90),
    ("active_days_ratio", lambda v: v if v >= 0.95 else _rolling(v, 1.0, 30),  # skip if already ~daily
     lambda v0, v1: f"Collect on your Soundbox every day for the next 30 days (90-day active share {v0 * 100:.0f}% → {v1 * 100:.0f}%)", 30),
    ("cashflow_volatility_index", lambda v: v * 0.8,
     lambda v0, v1: f"Steadier daily collections over the next 90 days (volatility {v0:.2f} → {v1:.2f}) by routing "
                    f"off-season and credit sales through Paytm QR", 90),
    ("monthly_gmv_lakh", lambda v: v * 1.15,
     lambda v0, v1: f"Move cash sales to QR to grow monthly UPI GMV 15% (₹{v0:.2f}L → ₹{v1:.2f}L) over the next 90 days", 90),
    ("payer_concentration_index", lambda v: min(v, 0.30),
     lambda v0, v1: f"Broaden your customer base over the next 90 days: top-5 payers {v0 * 100:.0f}% → {v1 * 100:.0f}% of GMV", 90),
]


_SHORT = {"repeat_sales_share": "more repeat-customer sales", "active_days_ratio": "collect every day",
          "cashflow_volatility_index": "steadier daily collections", "monthly_gmv_lakh": "move cash sales to QR",
          "payer_concentration_index": "a broader customer base"}


def _tip(sc: Scorecard, x: np.ndarray, changes: dict[int, float], score: int, limit: int, gmv_idx: int) -> tuple[int, int, float]:
    z = x.copy()
    for i, v in changes.items():
        z[i] = v
    ns = sc.score_vector(z)
    nl = limit_for(ns, z[gmv_idx] * 1e5, False)
    return ns, nl, apr_for(ns) - apr_for(score)


def counterfactuals(sc: Scorecard, feats: dict[str, float], fraud: dict[str, Any], score: int, limit: int,
                    decision: str | None = None) -> list[dict[str, Any]]:
    """Actionable, realistic tips. None for fraud-flagged or thin-file merchants (they get a review path instead).

    A tip is kept only if it is worth >= MIN_TIP_POINTS points or changes the limit or APR. On a score decline only
    tips that reach the cut-off are shown; if none does alone, one combined plan is returned (flagged multi_step).
    """
    if fraud.get("is_fraud_flagged") or decision in ("REJECTED_FRAUD", "DECLINED_THIN_FILE"):
        return []
    x = to_vector(feats, fraud)
    gi = FEATURES.index("monthly_gmv_lakh")
    declined = decision not in (None, "AUTO_APPROVED", "APPROVED_FLEX_EDI", "APPROVED_STARTER") or score < CUTOFF
    low_gmv = decision == "DECLINED_LOW_GMV"
    tips, changes_all = [], {}
    for name, fn, text, horizon in _CF:
        i = FEATURES.index(name)
        v0 = float(x[i])
        v1 = float(fn(v0))
        if abs(v1 - v0) < 1e-6:
            continue
        ns, nl, d_apr = _tip(sc, x, {i: v1}, score, limit, gi)
        d_score = ns - score
        if d_score <= 0 and not (low_gmv and nl > 0):  # on the low-GMV path a limit unlock is the goal
            continue
        changes_all[i] = v1
        if d_score < MIN_TIP_POINTS and nl <= limit:
            continue
        tips.append({
            "feature": name, "action": text(v0, v1), "horizon_days": horizon, "score_delta": d_score, "new_score": ns,
            "limit_delta_inr": max(0, nl - limit), "apr_delta_pct": round(d_apr, 1) if not declined else 0.0,
            "reaches_cutoff": ns >= CUTOFF, "multi_step": False,
        })
    if low_gmv:  # the blocker is GMV: only tips that actually unlock a limit
        return _finish([t for t in tips if t["limit_delta_inr"] > 0])
    if declined:
        tips = [t for t in tips if t["reaches_cutoff"]]
        if not tips and changes_all:
            ns, nl, _ = _tip(sc, x, changes_all, score, limit, gi)
            if ns >= CUTOFF:  # only a plan that actually reaches eligibility is shown
                tips = [{
                    "feature": "combined_plan",
                    "action": ("No single step is enough. Over the next 90 days, combine: "
                               + "; ".join(_SHORT[t[0]] for t in _CF if FEATURES.index(t[0]) in changes_all)),
                    "horizon_days": 90, "score_delta": ns - score, "new_score": ns, "limit_delta_inr": max(0, nl - limit),
                    "apr_delta_pct": 0.0, "reaches_cutoff": ns >= CUTOFF, "multi_step": True,
                }]
    return _finish(tips)


def _finish(tips: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for t in tips:
        t["text"] = (f"{t['action']} to unlock +{t['score_delta']} pts"
                     + (f", +₹{t['limit_delta_inr']:,} higher limit" if t["limit_delta_inr"] > 0 else "")
                     + (f" and {t['apr_delta_pct']:+.1f}% APR" if abs(t["apr_delta_pct"]) >= 0.05 else ""))
    tips.sort(key=lambda t: (-t["limit_delta_inr"], -t["score_delta"]))
    return tips[:4]


_SC: Scorecard | None = None


def get_scorecard() -> Scorecard:
    global _SC
    if _SC is None:
        _SC = Scorecard()
    return _SC
