"""End-to-end API smoke test: python smoke_test.py (backend on :8000, or set PULSE_API)."""
import json, sys, urllib.request, urllib.error
import os
B = os.environ.get("PULSE_API", "http://localhost:8000")
def call(method, path, body=None, role="MERCHANT"):
    req = urllib.request.Request(B + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "X-Role": role})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
fails = 0
def check(name, cond, extra=""):
    global fails
    print(("PASS " if cond else "FAIL ") + name, extra)
    fails += 0 if cond else 1
for s in ["kirana_ramesh", "electronics_priya", "fraud_vikram", "consumer_arjun"]:
    call("POST", "/api/consent/toggle", {"subject_id": s, "action": "grant"})
check("health", call("GET", "/api/health")[0] == 200)
for m in ["kirana_ramesh", "electronics_priya", "fraud_vikram"]:
    c, r = call("GET", f"/api/merchant/{m}/analyze")
    fe = r["flex_edi"]["summary"]
    check(f"analyze {m}", c == 200, f"score={r['scorecard']['score']} decision={r['decision']} limit={r['approved_limit']} "
          f"fixed_bounces={fe['fixed_bounces']} flex_bounces={fe['flex_bounces']} fraud={r['fraud']['circular_fraud_score']} | {r['forecast']['message']}")
c, r = call("GET", "/api/merchant/kirana_ramesh/analyze"); check("ramesh approved 60k", r["approved_limit"] == 60000 and r["decision"] == "AUTO_APPROVED")
c, r = call("GET", "/api/merchant/electronics_priya/analyze"); s = r["flex_edi"]["summary"]
check("priya fixed>=6 flex=0", s["fixed_bounces"] >= 6 and s["flex_bounces"] == 0 and r["approved_limit"] > 0)
c, r = call("GET", "/api/merchant/fraud_vikram/analyze"); check("vikram rejected", r["decision"] == "REJECTED_FRAUD")
c, r = call("POST", "/api/flex-edi/simulate", {"merchant_id": "electronics_priya", "flex_pct": 12}); check("flex simulate", c == 200, str(r.get("summary")))
c, r = call("GET", "/api/kfs/kirana_ramesh/hero_fincorp?flex_pct=8"); check("kfs get", c == 200, r.get("kfs_id", r))
c, r = call("GET", "/api/kfs/kirana_ramesh/aditya_birla?flex_pct=8"); kh = r.get("kfs_sha256", "0" * 64)
c, r = call("POST", "/api/kfs/accept", {"merchant_id": "kirana_ramesh", "lender_id": "aditya_birla", "flex_pct": 8, "cooling_off_acknowledged": True, "kfs_sha256": kh}); check("kfs accept (hash-bound)", c == 200, r.get("message"))
c, r = call("POST", "/api/kfs/accept", {"merchant_id": "kirana_ramesh", "lender_id": "aditya_birla", "flex_pct": 8, "cooling_off_acknowledged": False, "kfs_sha256": kh}); check("kfs accept w/o cooling-off -> 422", c == 422)
call("POST", "/api/checkout/reset", {"user_id": "consumer_arjun"}, role="RISK_OFFICER")
c, r = call("GET", "/api/checkout/preapproved?user_id=consumer_arjun")
check("checkout pre-approved line", c == 200 and r["pre_approved"], f"line={r.get('credit_line_inr')} balance={r.get('available_balance')}")
for cat, amt in [("Electricity Bill", 12000), ("Flight Booking", 15500), ("Hospital", 20000)]:
    c, r = call("POST", "/api/checkout/evaluate", {"user_id": "consumer_arjun", "merchant_category": cat, "checkout_amount": amt})
    o = r.get("offer") or {}
    check(f"checkout {cat}", c == 200 and r["decision"] == "APPROVED" and r["latency_ms"] < 150
          and o["installments"][0]["amount"] <= r["available_balance"], f"{r['decision']} {o.get('headline')} latency={r['latency_ms']}ms")
c, r = call("POST", "/api/checkout/evaluate", {"user_id": "consumer_arjun", "merchant_category": "Electricity Bill", "checkout_amount": 1850})
check("checkout no shortfall -> NOT_NEEDED", c == 200 and r["decision"] == "NOT_NEEDED")
b = {"user_id": "consumer_arjun", "merchant_category": "Electricity Bill", "checkout_amount": 12000}
check("checkout accept w/o KFS ack -> 422", call("POST", "/api/checkout/accept", {**b, "kfs_acknowledged": False})[0] == 422)
c, r = call("POST", "/api/checkout/accept", {**b, "kfs_acknowledged": True}); check("checkout accept", c == 200 and r["loan_id"].startswith("CHK-"), f"{r.get('loan_id')} cooling-off to {r.get('cooling_off_ends')}")
c, r = call("POST", "/api/checkout/evaluate", {"user_id": "consumer_arjun", "merchant_category": "Flight Booking", "checkout_amount": 15500})
check("checkout 2nd loan sees exposure", c == 200 and r["signals"]["existing_monthly_emi"] > 0, f"{r['decision']} counter={(r.get('counter_offer') or {}).get('type')}")
call("POST", "/api/checkout/reset", {"user_id": "consumer_arjun"}, role="RISK_OFFICER")
c, r = call("POST", "/api/economics/simulate", {"active_soundbox_merchants": 3000000, "eligible_pct": 35, "offer_conversion_pct": 12, "avg_loan_ticket_inr": 75000, "flex_edi_npa_reduction_bps": 180, "fraud_graph_prevention_pct": 85})
check("economics", c == 200, str(r.get("kpis", {}).get("annual_net_revenue_cr")) + " Cr")
check("economics negative -> 422", call("POST", "/api/economics/simulate", {"avg_loan_ticket_inr": -5})[0] == 422)
check("flex pct 50 -> 422", call("POST", "/api/flex-edi/simulate", {"merchant_id": "kirana_ramesh", "flex_pct": 50})[0] == 422)
check("RBAC merchant audit -> 403", call("GET", "/api/risk/audit-logs")[0] == 403)
c, r = call("GET", "/api/risk/audit-logs", role="RISK_OFFICER"); check("audit logs risk", c == 200 and r["chain"]["valid"], f"rows={r['chain']['rows']}")
c, r = call("GET", "/api/risk/fraud-graph?merchant_id=fraud_vikram", role="RISK_OFFICER")
check("fraud graph", c == 200 and any(e["is_suspicious"] for e in r["graph"]["edges"]), f"nodes={len(r['graph']['nodes'])}")
call("POST", "/api/consent/toggle", {"subject_id": "kirana_ramesh", "action": "revoke"})
check("revoked consent -> 403", call("GET", "/api/merchant/kirana_ramesh/analyze")[0] == 403)
call("POST", "/api/consent/toggle", {"subject_id": "kirana_ramesh", "action": "grant"})
check("re-granted -> 200", call("GET", "/api/merchant/kirana_ramesh/analyze")[0] == 200)
print("\nFAILURES:", fails); sys.exit(1 if fails else 0)
