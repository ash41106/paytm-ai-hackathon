"""F8 unit economics: base-case recompute, DLG cap, loss sensitivity, validation, break-even, scenarios, tornado."""
import pytest

import main
import unit_economics as ue
from scorecard_ml import get_scorecard

BASE = main.EconomicsRequest().model_dump()
BASE.pop("scenario")


def _sim(**kw):
    return ue.simulate({**BASE, **kw}, get_scorecard().pd_at)


def test_base_case_recompute_by_hand():
    r = _sim()
    pl, an = r["per_loan"], r["annual"]
    t, yrs = BASE["avg_loan_ticket_inr"], BASE["tenure_days"] / 365
    interest = t * BASE["apr_pct"] / 100 * yrs
    assert pl["borrower_interest_inr"] == pytest.approx(interest, abs=0.01)
    fee = t * BASE["lender_fee_pct"] / 100 * (1 - BASE["bridge_share_pct"] / 100)
    assert pl["paytm_fee_share_inr"] == pytest.approx(fee * BASE["fee_share_pct"] / 100, abs=0.01)
    lr = pl["expected_loss_rate_pct"] / 100
    assert pl["paytm_interest_share_inr"] == pytest.approx(interest * (1 - lr) * BASE["interest_share_pct"] / 100, abs=0.05)
    assert pl["paytm_collection_fee_inr"] == pytest.approx((t + interest) * (1 - lr) * BASE["collection_fee_pct"] / 100, abs=0.05)
    net = (pl["paytm_fee_share_inr"] + pl["paytm_interest_share_inr"] + pl["paytm_collection_fee_inr"] - pl["dlg_payout_inr"]
           - pl["cost_to_serve_inr"] - pl["scoring_allocated_inr"])
    assert pl["net_inr"] == pytest.approx(net, abs=0.05) and "allocated scoring" in pl["net_definition"]
    assert sum(pl["cost_to_serve_breakdown"].values()) == pytest.approx(BASE["cost_to_serve_inr"], abs=0.05)
    cycles = 1 + (365 / BASE["tenure_days"] - 1) * BASE["repeat_pct"] / 100
    loans = BASE["active_soundbox_merchants"] * 0.35 * 0.12 * cycles
    assert an["loans"] == int(loans)
    assert an["net_cr"] == pytest.approx(loans * pl["net_inr"] / 1e7, abs=0.02)  # one definition
    assert pl["scoring_allocated_inr"] == pytest.approx(BASE["active_soundbox_merchants"] * 0.35 * 6 / loans, abs=0.01)
    assert an["dlg_topup_cash_cr"] == an["dlg_payout_cr"] and an["dlg_deposit_cash_cr"] > 0 and "return_on_dlg_capital_pct" not in an
    assert pl["within_apr_cap"] and pl["all_in_apr_pct"] <= 36


def test_loss_rate_from_scorecard_bands():
    r = _sim()
    sc = get_scorecard()
    pds = r["losses"]["band_pd_annual_pct"]
    assert pds["750+"] < pds["600+"]  # better band, lower PD
    k = BASE["pd_multiplier"]
    assert k == 2.5 and BASE["flex_loss_reduction_pct"] == 0  # calibrated up; no Flex credit in the base case
    pd_annual = sum(ue.DEFAULT_BAND_MIX[b] * min(0.99, sc.pd_at(m) * k)
                    for b, m in {"750+": 775, "720+": 735, "680+": 700, "640+": 660, "600+": 620}.items())
    assert r["per_loan"]["pd_annual_pct"] == pytest.approx(pd_annual * 100, abs=0.01)
    pd_loan = 1 - (1 - pd_annual) ** (BASE["tenure_days"] / 365)
    assert r["per_loan"]["expected_loss_rate_pct"] == pytest.approx(pd_loan * 0.65 * 100, abs=0.002)
    assert r["per_loan"]["annual_credit_cost_pct"] == pytest.approx(pd_loan * 0.65 * 365 / BASE["tenure_days"] * 100, abs=0.01)
    assert "F3" in r["losses"]["flex_source"]


def test_dlg_payout_capped():
    for mult in (1, 5):
        r = _sim(pd_multiplier=mult, dlg_pct=5)
        assert r["per_loan"]["dlg_payout_inr"] <= 0.05 * BASE["avg_loan_ticket_inr"] + 1e-6
    r = _sim(pd_multiplier=5, dlg_pct=1)
    assert r["per_loan"]["dlg_payout_inr"] == pytest.approx(0.01 * BASE["avg_loan_ticket_inr"], abs=0.01)


def test_net_falls_as_losses_rise_and_break_even():
    nets = [_sim(pd_multiplier=m)["annual"]["net_cr"] for m in (0.5, 1, 2, 3)]
    assert nets == sorted(nets, reverse=True)
    r = _sim()
    be = r["break_even"]["loss_rate_pct"]
    assert be is not None and be > r["per_loan"]["expected_loss_rate_pct"]
    # at the break-even loss rate the per-loan net is ~0
    lo, hi = 1.0, 200.0  # find the PD multiplier that produces the break-even loss rate, independently
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _sim(pd_multiplier=mid)["per_loan"]["expected_loss_rate_pct"] < be else (lo, mid)
    assert abs(_sim(pd_multiplier=lo)["per_loan"]["net_inr"]) < 1
    assert _sim(dlg_pct=0)["break_even"]["loss_rate_pct"] is None  # no DLG: Paytm never bears losses


def test_scenarios_and_tornado():
    r = _sim()
    s = r["scenarios"]
    assert s["bear"]["annual_net_cr"] < s["base"]["annual_net_cr"] < s["bull"]["annual_net_cr"]
    t = r["tornado"]
    assert {x["lever"] for x in t} == set(ue.TORNADO_LEVERS) and t[0]["swing_cr"] >= t[-1]["swing_cr"]
    assert "ILLUSTRATIVE" in r["illustrative"]["label"]
    assert "net" not in r["illustrative"]


def test_endpoint_validation_and_defaults(consented):
    assert consented.post("/api/economics/simulate", json={"dlg_pct": 6}).status_code == 422
    assert consented.post("/api/economics/simulate", json={"apr_pct": 40}).status_code == 422
    assert consented.post("/api/economics/simulate", json={"scenario": "moon"}).status_code == 422
    assert consented.post("/api/economics/simulate", json={"flex_edi_npa_reduction_bps": 1}).status_code == 422  # old field
    d = consented.get("/api/economics/defaults").json()
    assert d["avg_loan_ticket_inr"] == BASE["avg_loan_ticket_inr"] and d["tenure_days"] == BASE["tenure_days"]
    assert d["apr_pct"] == BASE["apr_pct"] and d["lender_fee_pct"] == BASE["lender_fee_pct"]
    r = consented.post("/api/economics/simulate", json={"scenario": "bear"}).json()
    assert r["scenario"] == "bear"



# ---------------- round 2 ----------------
def test_bear_case_annual_credit_cost_at_least_3pct_and_flex_only_in_bull():
    s = _sim()["scenarios"]
    assert s["bear"]["annual_credit_cost_pct"] >= 3.0
    assert (s["bear"]["pd_multiplier"], s["base"]["pd_multiplier"], s["bull"]["pd_multiplier"]) == (4.0, 2.5, 1.5)
    assert s["bear"]["flex_loss_reduction_pct"] == 0 and s["base"]["flex_loss_reduction_pct"] == 0
    assert s["bull"]["flex_loss_reduction_pct"] > 0


def test_pool_level_dlg():
    r = _sim(dlg_pct=0.5)
    an = r["annual"]
    assert an["dlg_payout_cr"] == pytest.approx(min(0.005 * an["disbursed_cr"], an["pool_losses_cr"]), abs=0.02)
    assert an["lender_bears_cr"] == pytest.approx(an["pool_losses_cr"] - an["dlg_payout_cr"], abs=0.02) and an["lender_bears_cr"] > 0
    full = _sim(dlg_pct=5)["annual"]
    assert full["paytm_share_of_losses_pct"] == 100.0  # losses below the cap: Paytm bears them all


def test_model_vs_cfo_plan_and_levers():
    r = _sim()
    v = r["views"]
    assert v["cfo_plan"]["pd_multiplier"] == 3.0 and v["cfo_plan"]["flex_loss_reduction_pct"] == 0
    assert v["model_scorecard"]["annual_net_cr"] > r["annual"]["net_cr"] > v["cfo_plan"]["annual_net_cr"]
    be = r["break_even_pd_multiplier"]
    assert be and abs(_sim(pd_multiplier=be)["annual"]["net_cr"]) < 0.05
    for lv in r["levers_to_profit_cfo_plan"]:
        if lv["break_even_value"] is not None:
            q = {**BASE, **{"pd_multiplier": 3.0, "lgd_pct": 70.0, "flex_loss_reduction_pct": 0.0}, lv["lever"]: lv["break_even_value"]}
            assert abs(ue.simulate(q, get_scorecard().pd_at)["annual"]["net_cr"]) < 0.2  # value rounded to 2 dp
