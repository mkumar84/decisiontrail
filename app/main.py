"""DecisionTrail API: a decision layer that proves meaningful human review of AI-assisted adverse claim decisions.

Fictional carrier (Meridian Insurance Group), synthetic data only.
"""
import os
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import logic
from .db import ContradictionResolution, DecisionRecord, Draft, ReviewEvent, SessionLocal, init_db

app = FastAPI(title="DecisionTrail API", version="0.1.0",
              description="Proves meaningful human review of AI-assisted adverse claim decisions. Synthetic data for the fictional Meridian Insurance Group.")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "*").split(","), allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def startup():
    init_db()
    from .seed import seed_if_empty
    s = SessionLocal()
    try:
        seed_if_empty(s)
    finally:
        s.close()


def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def claim_or_404(claim_id):
    c = logic.get_claim(claim_id)
    if not c:
        raise HTTPException(404, f"Unknown claim {claim_id}")
    return c


def events_for(s, claim_id, examiner):
    rows = s.execute(select(ReviewEvent).where(ReviewEvent.claim_id == claim_id, ReviewEvent.examiner == examiner)).scalars().all()
    return [{"event_type": r.event_type, "finding_id": r.finding_id, "document_id": r.document_id, "seconds": r.seconds} for r in rows]


def resolutions_for(s, claim_id, examiner):
    rows = s.execute(select(ContradictionResolution).where(ContradictionResolution.claim_id == claim_id, ContradictionResolution.examiner == examiner).order_by(ContradictionResolution.id)).scalars().all()
    return {r.contradiction_id: {"resolution": r.resolution, "note": r.note} for r in rows}


def priors_for(s, examiner, exclude_claim=None):
    rows = s.execute(select(DecisionRecord).where(DecisionRecord.examiner == examiner).order_by(DecisionRecord.id.desc()).limit(logic.POLICY["rationale_similarity_window"])).scalars().all()
    return [(r.record_id, r.payload.get("rationale", "")) for r in rows if r.claim_id != exclude_claim]


def gate_for(s, c, examiner, letter, rationale):
    return logic.evaluate_gate(c, events_for(s, c["id"], examiner), letter, rationale,
                               priors=priors_for(s, examiner, c["id"]), resolutions=resolutions_for(s, c["id"], examiner))


def latest_draft(s, claim_id, examiner):
    return s.execute(select(Draft).where(Draft.claim_id == claim_id, Draft.examiner == examiner).order_by(Draft.id.desc())).scalars().first()


def record_dict(r):
    return {"record_id": r.record_id, "claim_id": r.claim_id, "examiner": r.examiner, "decision": r.decision,
            "created_at": r.created_at.isoformat() if r.created_at else None, "prev_hash": r.prev_hash, "hash": r.hash, "payload": r.payload}


# ---------- Meta ----------
@app.get("/")
def root():
    return {"service": "DecisionTrail API", "carrier": logic.CLAIMS["carrier"], "docs": "/docs", "note": logic.CLAIMS["note"]}


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/policy")
def policy():
    return logic.POLICY


# ---------- Claims ----------
@app.get("/claims")
def list_claims(s: Session = Depends(db)):
    sealed = {r.claim_id for r in s.execute(select(DecisionRecord)).scalars().all()}
    return [{k: c[k] for k in ("id", "claimant", "occupation", "occupation_demand", "condition", "proposed_action", "adverse", "assigned_examiner", "file_pages", "benefit_status")}
            | {"status": "Decision sealed" if c["id"] in sealed else ("Awaiting review" if c["adverse"] else "Ready to approve"),
               "outside_signals": len(logic.signals_for(c["id"]))}
            for c in logic.CLAIMS["claims"]]


@app.get("/claims/{claim_id}")
def get_claim(claim_id: str):
    c = claim_or_404(claim_id)
    return {**{k: v for k, v in c.items() if k != "findings"}, "outside_signals": logic.ledger(claim_id)}


@app.get("/claims/{claim_id}/balance")
def balance(claim_id: str):
    return logic.evidence_balance(claim_or_404(claim_id))


class EventIn(BaseModel):
    examiner: str
    event_type: Literal["open_finding", "open_document", "dwell"]
    finding_id: Optional[str] = None
    document_id: Optional[str] = None
    seconds: int = Field(0, ge=0, le=3600)


@app.post("/claims/{claim_id}/events")
def add_event(claim_id: str, e: EventIn, s: Session = Depends(db)):
    c = claim_or_404(claim_id)
    if e.finding_id and e.finding_id not in {f["id"] for f in c["findings"]}:
        raise HTTPException(422, "Unknown finding")
    s.add(ReviewEvent(claim_id=claim_id, **e.model_dump()))
    s.commit()
    return {"ok": True, "events": events_for(s, claim_id, e.examiner)}


class DraftIn(BaseModel):
    examiner: str
    letter: str
    rationale: str = ""


@app.put("/claims/{claim_id}/draft")
def save_draft(claim_id: str, d: DraftIn, s: Session = Depends(db)):
    claim_or_404(claim_id)
    s.add(Draft(claim_id=claim_id, **d.model_dump()))
    s.commit()
    return {"ok": True}


@app.get("/claims/{claim_id}/review")
def review_state(claim_id: str, examiner: str, s: Session = Depends(db)):
    """Everything the workbench needs: letter, rationale, gate status and signals."""
    c = claim_or_404(claim_id)
    d = latest_draft(s, claim_id, examiner)
    letter = d.letter if d else c["ai_draft"]
    rationale = d.rationale if d else ""
    gate = gate_for(s, c, examiner, letter, rationale)
    return {"claim_id": claim_id, "examiner": examiner, "ai_draft": c["ai_draft"], "letter": letter, "rationale": rationale, "gate": gate}


class GateIn(BaseModel):
    examiner: str
    letter: str
    rationale: str = ""


@app.post("/claims/{claim_id}/gate")
def gate(claim_id: str, g: GateIn, s: Session = Depends(db)):
    c = claim_or_404(claim_id)
    return gate_for(s, c, g.examiner, g.letter, g.rationale)


class ResolutionIn(BaseModel):
    examiner: str
    resolution: Literal["supports_claimant", "supports_ai_draft", "needs_more_information"]
    note: str


@app.post("/claims/{claim_id}/contradictions/{contradiction_id}/resolve")
def resolve_contradiction(claim_id: str, contradiction_id: str, r: ResolutionIn, s: Session = Depends(db)):
    c = claim_or_404(claim_id)
    if contradiction_id not in {x["id"] for x in c.get("contradictions", [])}:
        raise HTTPException(404, "Unknown contradiction")
    s.add(ContradictionResolution(claim_id=claim_id, contradiction_id=contradiction_id, **r.model_dump()))
    s.commit()
    return {"ok": True, "contradictions": logic.contradiction_status(c, resolutions_for(s, claim_id, r.examiner))}


class SignoffIn(BaseModel):
    examiner: str
    decision: Literal["proceed", "reverse", "refer_to_medical"]
    letter: str
    rationale: str


@app.post("/claims/{claim_id}/signoff")
def signoff(claim_id: str, body: SignoffIn, s: Session = Depends(db)):
    return create_record(s, claim_id, body.examiner, body.decision, body.letter, body.rationale)


def create_record(s, claim_id, examiner, decision, letter, rationale, decided_at=None, source="live"):
    """Run the release gate and seal a decision into the hash chain. Used by sign-off and by the demo seed."""
    c = claim_or_404(claim_id)
    events = events_for(s, claim_id, examiner)
    adverse_outcome = c["adverse"] and decision == "proceed"
    resolutions = resolutions_for(s, claim_id, examiner)
    if adverse_outcome:
        g = gate_for(s, c, examiner, letter, rationale)
    else:
        g = {"applies": False, "passed": True, "checks": [], "warnings": [],
             "signals": {"draft_delta": logic.draft_delta(c["ai_draft"], letter), "contrary_dwell_seconds": 0,
                         "findings_opened": sorted({e["finding_id"] for e in events if e["finding_id"]}),
                         "rationale_overlap_pct": logic.rationale_overlap_with_draft(rationale, c["ai_draft"]),
                         "rationale_similarity": logic.rationale_similarity(rationale, priors_for(s, examiner, claim_id)),
                         "draft_statements": logic.draft_check(c, letter),
                         "contradictions": logic.contradiction_status(c, resolutions)}}
    if adverse_outcome and not g["passed"]:
        raise HTTPException(409, {"message": "Release gate not passed", "gate": g})

    prev = s.execute(select(DecisionRecord).order_by(DecisionRecord.id.desc())).scalars().first()
    prev_hash = prev.hash if prev else logic.GENESIS
    count = s.query(DecisionRecord).count()
    balance = logic.evidence_balance(c)
    payload = {
        "claim_id": claim_id,
        "claimant": c["claimant"],
        "proposed_action": c["proposed_action"],
        "adverse": adverse_outcome,
        "decision": decision,
        "examiner": examiner,
        "decided_at": (decided_at or datetime.now(timezone.utc)).isoformat(),
        "source": source,
        "rationale": rationale,
        "final_letter": letter,
        "ai_draft": c["ai_draft"],
        "evidence_viewed": g["signals"]["findings_opened"],
        "evidence_for_claimant": [f["id"] for f in balance["for_claimant"]],
        "evidence_against_claimant": [f["id"] for f in balance["against_claimant"]],
        "gate": g,
        "outside_data": logic.ledger(claim_id, {claim_id: letter}),
        "model": {"evidence_engine": "simulated-claims-ie-v3", "drafting_model": "simulated-drafter-2026.11", "prompt_version": "adverse-letter-v14"},
        "policy_version": logic.POLICY["version"],
    }
    h = logic.seal(prev_hash, payload)
    rec = DecisionRecord(record_id=f"DT-{count + 1:05d}", claim_id=claim_id, examiner=examiner, decision=decision, payload=payload, prev_hash=prev_hash, hash=h)
    if decided_at:
        rec.created_at = decided_at
    s.add(rec)
    s.commit()
    return record_dict(rec)


# ---------- Records ----------
@app.get("/records")
def records(s: Session = Depends(db)):
    return [record_dict(r) for r in s.execute(select(DecisionRecord).order_by(DecisionRecord.id.desc())).scalars().all()]


@app.get("/records/verify")
def verify(s: Session = Depends(db)):
    rows = s.execute(select(DecisionRecord).order_by(DecisionRecord.id)).scalars().all()
    prev = logic.GENESIS
    for r in rows:
        if r.prev_hash != prev or logic.seal(prev, r.payload) != r.hash:
            return {"intact": False, "broken_at": r.record_id, "records": len(rows)}
        prev = r.hash
    return {"intact": True, "records": len(rows), "head": prev}


@app.get("/records/{record_id}")
def record(record_id: str, s: Session = Depends(db)):
    r = s.execute(select(DecisionRecord).where(DecisionRecord.record_id == record_id)).scalars().first()
    if not r:
        raise HTTPException(404, "Unknown record")
    return record_dict(r)


def osfi_for(s, r):
    ex = [record_dict(x) for x in s.execute(select(DecisionRecord).where(DecisionRecord.examiner == r.examiner, DecisionRecord.id <= r.id)).scalars().all()]
    return logic.osfi_view(r.payload, ex)


@app.get("/records/{record_id}/osfi-view")
def osfi_view(record_id: str, s: Session = Depends(db)):
    """What an OSFI E-23 reviewer is likely to pull first from this record (illustrative)."""
    r = s.execute(select(DecisionRecord).where(DecisionRecord.record_id == record_id)).scalars().first()
    if not r:
        raise HTTPException(404, "Unknown record")
    return osfi_for(s, r)


@app.get("/records/{record_id}/packet", response_class=PlainTextResponse)
def packet(record_id: str, s: Session = Depends(db)):
    """Exam and litigation packet as Markdown, mapped to controls."""
    r = s.execute(select(DecisionRecord).where(DecisionRecord.record_id == record_id)).scalars().first()
    if not r:
        raise HTTPException(404, "Unknown record")
    p = r.payload
    c = logic.get_claim(r.claim_id)
    bal = logic.evidence_balance(c)
    by_id = {f["id"]: f for f in bal["against_claimant"] + bal["for_claimant"]}
    lines = [
        f"# Decision record {r.record_id}",
        "",
        f"Meridian Insurance Group (fictional) | Claim {r.claim_id} | {p['claimant']}",
        f"Decided {p['decided_at']} by {p['examiner']} | Decision: {p['decision']} | Policy {p['policy_version']}",
        f"Record hash `{r.hash}` (previous `{r.prev_hash[:16]}...`)",
        *(["Seeded example decision for the demo (synthetic)."] if p.get("source") == "seeded example" else []),
        "",
        "## OSFI E-23 view (illustrative)",
        *osfi_lines(osfi_for(s, r)),
        "",
        "## Examiner rationale",
        p["rationale"] or "(none)",
        "",
        "## Release gate",
    ]
    if p["gate"]["applies"]:
        for ch in p["gate"]["checks"]:
            lines.append(f"- {'PASS' if ch['passed'] else 'FAIL'} {ch['id']} {ch['name']}: {ch['detail']} [{ch['control']}]")
        for w in p["gate"]["warnings"]:
            lines.append(f"- NOTE {w['id']}: {w['message']}")
    else:
        lines.append("- Not an adverse outcome; gate not applied.")
    sig = p["gate"]["signals"]
    lines += [
        "",
        "## Review-quality signals",
        f"- AI draft unchanged in final letter: {sig['draft_delta']['unchanged_pct']}%",
        f"- Time on evidence for the claimant: {sig['contrary_dwell_seconds']}s",
        f"- Rationale copied from AI draft: {sig['rationale_overlap_pct']}%",
        "",
        "## Evidence viewed",
    ]
    for fid in p["evidence_for_claimant"] + p["evidence_against_claimant"]:
        f = by_id[fid]
        mark = "viewed" if fid in p["evidence_viewed"] else "not opened"
        side = "for claimant" if f["stance"] == "for" else "against claimant"
        lines.append(f"- {fid} ({side}, {f['weight']}, {mark}): {f['summary']} [{f['document']} p.{f['page']}]")
    lines += ["", "## Outside data ledger"]
    for o in p["outside_data"] or [{"id": "-", "description": "None", "source_type": "", "legal_basis": "", "policy_status": "", "cited_in_current_letter": False}]:
        lines.append(f"- {o['id']} {o['description']} ({o['source_type']}): basis '{o['legal_basis']}', policy {o['policy_status']}, cited in letter: {'yes' if o['cited_in_current_letter'] else 'no'}")
    lines += ["", "## Regulatory mapping"]
    lines += [f"- {k}: {v}" for k, v in logic.POLICY["controls"].items()]
    lines += ["", "## Models", f"- {p['model']}", "", "## Final letter", "```", p["final_letter"], "```",
              "", "Synthetic demonstration record. Not legal advice."]
    return "\n".join(lines)


def osfi_lines(v):
    m = v["1_model_identity"]
    out = ["Model identity:"]
    for x in m["models"]:
        out.append(f"- {x['model_id']}: {x.get('role', 'not in inventory')}, risk rating {x.get('risk_rating', 'n/a')}, last validated {x.get('last_validated', 'n/a')}, {x.get('third_party_note', '')}")
    out.append(f"- Prompt {m['prompt_version']} approved: {'yes' if m['prompt_approved'] else 'no'}; policy {m['policy_version']}")
    e = v["2_effective_challenge"]
    out += ["Effective challenge:",
            f"- Outcome differs from AI proposal: {'yes' if e['outcome_differs_from_ai_proposal'] else 'no'} ({e['decision']})",
            f"- AI draft unchanged: {e['ai_draft_unchanged_pct']}%; rationale copied from AI: {e['rationale_copied_from_ai_pct']}%",
            f"- Evidence for claimant viewed: {e['evidence_for_claimant_viewed']}; contradictions resolved: {e['contradictions_resolved']}",
            f"- AI statements flagged: {e['ai_statements_flagged']}; removed from letter: {e['flagged_statements_removed']}"]
    mo = v["3_monitoring"]
    out += ["Monitoring (this examiner, adverse sign-offs to date):",
            f"- Sign-offs: {mo['examiner_adverse_signoffs']}; near-verbatim rate: {mo['examiner_near_verbatim_rate_pct']}%; max rationale similarity: {mo['examiner_max_rationale_similarity_pct']}%"]
    return out


# ---------- Analytics ----------
@app.get("/analytics/team")
def team():
    return logic.team_review_quality()


@app.get("/analytics/experiment")
def exp():
    return logic.experiment()


@app.get("/analytics/bias")
def bias():
    return logic.bias_test()


@app.get("/analytics/kpis")
def kpis(s: Session = Depends(db)):
    return logic.kpis([record_dict(r) for r in s.execute(select(DecisionRecord)).scalars().all()])


@app.get("/ledger")
def get_ledger():
    return logic.ledger()


@app.post("/demo/reset")
def reset(s: Session = Depends(db)):
    """Restore the demo to its starting state: clear live reviews, then re-seed the example decisions."""
    from .seed import seed_if_empty
    for m in (ReviewEvent, Draft, DecisionRecord, ContradictionResolution):
        s.query(m).delete()
    s.commit()
    n = seed_if_empty(s)
    return {"ok": True, "seeded_records": n}
