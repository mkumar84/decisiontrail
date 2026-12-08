import os

os.environ["DATABASE_URL"] = "sqlite:///./test_dt.db"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

EX = "EX-07"
CLAIM = "MIG-LTD-23-0881"
GOOD_RATIONALE = (
    "I reviewed the two-day exercise test and the clinic notes on the shopping trip, which document a crash afterwards. "
    "The running post predates her illness by three years, so I am not relying on it. "
    "I am referring the file for an independent review of the CPET results before any change to benefits."
)


def client():
    c = TestClient(app)
    c.__enter__()
    c.post("/demo/reset")
    return c


def test_claims_listed():
    c = client()
    r = c.get("/claims").json()
    assert len(r) == 10
    assert {x["id"] for x in r} >= {CLAIM}


def test_balance_surfaces_contrary_evidence():
    c = client()
    b = c.get(f"/claims/{CLAIM}/balance").json()
    assert b["high_weight_for_claimant"] == ["F3", "F4"]


def test_gate_blocks_rubber_stamp():
    c = client()
    ai = c.get(f"/claims/{CLAIM}").json()["ai_draft"]
    r = c.post(f"/claims/{CLAIM}/signoff", json={"examiner": EX, "decision": "proceed", "letter": ai, "rationale": "Agree."})
    assert r.status_code == 409
    gate = r.json()["detail"]["gate"]
    failed = {ch["id"] for ch in gate["checks"] if not ch["passed"]}
    assert failed == {"G1", "G2", "G3"}
    assert any(w["id"] == "W1" for w in gate["warnings"])


def test_gate_passes_after_real_review_and_record_chain():
    c = client()
    for fid in ("F3", "F4", "F5"):
        c.post(f"/claims/{CLAIM}/events", json={"examiner": EX, "event_type": "open_finding", "finding_id": fid, "seconds": 40})
    letter = ("Dear Ms. Moreno,\n\nAfter reviewing your file, including your two-day exercise test, we are referring your claim "
              "for an independent review of the test results. Your benefits continue in the meantime.\n\nSincerely,\nMeridian")
    g = c.post(f"/claims/{CLAIM}/gate", json={"examiner": EX, "letter": letter, "rationale": GOOD_RATIONALE}).json()
    assert g["passed"], g
    r = c.post(f"/claims/{CLAIM}/signoff", json={"examiner": EX, "decision": "proceed", "letter": letter, "rationale": GOOD_RATIONALE})
    assert r.status_code == 200
    rec = r.json()
    assert rec["record_id"] == "DT-00008"
    # approval needs no gate
    r2 = c.post("/claims/MIG-LTD-25-0510/signoff", json={"examiner": "EX-02", "decision": "proceed", "letter": "Approved.", "rationale": ""})
    assert r2.status_code == 200
    v = c.get("/records/verify").json()
    assert v == {"intact": True, "records": 9, "head": r2.json()["hash"]}
    pk = c.get(f"/records/{rec['record_id']}/packet").text
    assert "PASS G1" in pk and "Outside data ledger" in pk
    assert "Quebec Law 25" in pk and "OSFI Guideline E-23" in pk


def test_analytics():
    c = client()
    t = c.get("/analytics/team").json()
    assert t["teams"]["Team Central"]["coaching_flags"] >= 1
    e = c.get("/analytics/experiment").json()
    assert e["arms"]["treatment"]["overturn_rate_pct"] < e["arms"]["control"]["overturn_rate_pct"]
    b = c.get("/analytics/bias").json()
    assert b["alert"] is True
    assert b["adverse_rate_ratio_excl_social_media"] > b["adverse_rate_ratio"]


def test_experiment_iterations_and_guardrail():
    c = client()
    e = c.get("/analytics/experiment").json()
    v1, v2 = e["iterations"]
    assert (v1["iteration"], v2["iteration"]) == ("v0.1", "v0.2")
    assert v1["guardrail_status"] == "over_target"
    assert v2["guardrail_status"] == "within_target"
    assert v2["added_minutes_per_decision"] < v1["added_minutes_per_decision"]
    assert e["guardrail_target_minutes"] == 5 and e["guardrail_max_added_minutes"] == 7


def test_seeded_records_pass_through_the_gate():
    c = client()
    recs = c.get("/records").json()
    assert len(recs) == 7
    assert all(r["payload"]["source"] == "seeded example" for r in recs)
    proceed_adverse = [r for r in recs if r["payload"]["adverse"]]
    assert [r["claim_id"] for r in proceed_adverse] == ["MIG-STD-26-0203"]
    assert proceed_adverse[0]["payload"]["gate"]["passed"]
    assert c.get("/records/verify").json()["intact"]
    k = c.get("/analytics/kpis").json()
    assert k["sealed_records"] == 7 and k["adverse_with_complete_record_pct"] == 100.0
    status = {x["id"]: x["status"] for x in c.get("/claims").json()}
    assert status["MIG-LTD-23-0881"] == "Awaiting review"


def test_new_claims_have_balanced_traps():
    c = client()
    b = c.get("/claims/MIG-LTD-24-0933/balance").json()
    assert set(b["high_weight_for_claimant"]) == {"F2", "F3"}
    ai = c.get("/claims/MIG-LTD-25-0612").json()["ai_draft"]
    g = c.post("/claims/MIG-LTD-25-0612/gate", json={"examiner": "EX-05", "letter": ai, "rationale": ""}).json()
    assert {ch["id"] for ch in g["checks"] if not ch["passed"]} == {"G1", "G2", "G3"}
