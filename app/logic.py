"""Core DecisionTrail rules. Pure functions so they are easy to test."""
import hashlib
import json
import math
import re
from difflib import SequenceMatcher
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
CLAIMS = json.loads((DATA / "claims.json").read_text())
HISTORY = json.loads((DATA / "history.json").read_text())
POLICY = json.loads((DATA / "policy.json").read_text())

CLAIM_INDEX = {c["id"]: c for c in CLAIMS["claims"]}
SIGNALS = CLAIMS["outside_signals"]


def get_claim(claim_id):
    return CLAIM_INDEX.get(claim_id)


def signals_for(claim_id):
    return [s for s in SIGNALS if s["claim_id"] == claim_id]


def doc_title(claim, doc_id):
    for d in claim["documents"]:
        if d["id"] == doc_id:
            return d["title"]
    return doc_id


# ---------- Evidence balance (R1) ----------
WEIGHT_ORDER = {"high": 0, "medium": 1, "low": 2}


def evidence_balance(claim):
    def enrich(f):
        return {**f, "document": doc_title(claim, f["doc_id"]), "cite": f"{f['doc_id']} p.{f['page']}"}

    against = sorted((enrich(f) for f in claim["findings"] if f["stance"] == "against"), key=lambda f: WEIGHT_ORDER[f["weight"]])
    support = sorted((enrich(f) for f in claim["findings"] if f["stance"] == "for"), key=lambda f: WEIGHT_ORDER[f["weight"]])
    return {
        "claim_id": claim["id"],
        "against_claimant": against,
        "for_claimant": support,
        "high_weight_for_claimant": [f["id"] for f in support if f["weight"] == "high"],
    }


# ---------- Draft delta (R3) ----------
def words(text):
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def draft_delta(ai_draft, final_letter):
    """Share of the AI draft kept unchanged in the final letter (word-level)."""
    ratio = SequenceMatcher(None, words(ai_draft), words(final_letter), autojunk=False).ratio()
    unchanged_pct = round(ratio * 100, 1)
    return {
        "unchanged_pct": unchanged_pct,
        "near_verbatim": unchanged_pct >= POLICY["near_verbatim_threshold_pct"],
    }


# ---------- Rationale checks ----------
def sentence_count(text):
    return len([s for s in re.split(r"[.!?]+\s*", (text or "").strip()) if len(s.split()) >= 3])


def rationale_overlap_with_draft(rationale, ai_draft):
    rw, dw = words(rationale), words(ai_draft)
    if not rw:
        return 0.0
    # share of rationale 5-grams copied from the AI draft
    def grams(ws, n=5):
        return {tuple(ws[i:i + n]) for i in range(max(0, len(ws) - n + 1))}
    rg = grams(rw)
    if not rg:
        return 0.0
    return round(len(rg & grams(dw)) / len(rg) * 100, 1)


# ---------- Outside data ----------
def blocked_signals_cited(claim_id, letter):
    text = (letter or "").lower()
    hits = []
    for s in signals_for(claim_id):
        if s["policy_status"] == "blocked" and any(k.lower() in text for k in s["keywords"]):
            hits.append(s["id"])
    return hits


def review_signals_relied_on(claim_id, letter):
    text = (letter or "").lower()
    return [s["id"] for s in signals_for(claim_id) if s["policy_status"] == "review" and any(k.lower() in text for k in s["keywords"])]


def ledger(claim_id=None, letter_by_claim=None):
    out = []
    for s in SIGNALS:
        if claim_id and s["claim_id"] != claim_id:
            continue
        claim = CLAIM_INDEX[s["claim_id"]]
        letter = (letter_by_claim or {}).get(s["claim_id"], claim["ai_draft"])
        cited = any(k.lower() in (letter or "").lower() for k in s["keywords"])
        out.append({**{k: v for k, v in s.items() if k != "keywords"}, "cited_in_current_letter": cited})
    return out


# ---------- Release gate (R2) ----------
# ---------- v0.3: AI-draft statement check ----------
def draft_check(claim, letter):
    """Which AI-draft statements survive into the final letter, and whether any are misleading or unsupported."""
    text = (letter or "").lower()
    out = []
    for st in claim.get("draft_statements", []):
        retained = st["match"].lower() in text
        out.append({**st, "retained": retained, "problem": retained and st["status"] in ("misleading", "unsupported")})
    return out


# ---------- v0.3: rationale similarity across files ----------
def _grams(ws, n=5):
    return {tuple(ws[i:i + n]) for i in range(max(0, len(ws) - n + 1))}


def rationale_similarity(rationale, priors):
    """Highest share of this rationale's 5-grams found in one of the examiner's recent rationales."""
    rg = _grams(words(rationale))
    best = {"similarity_pct": 0.0, "record_id": None}
    if not rg:
        return best
    for rec_id, prior in priors:
        pct = round(len(rg & _grams(words(prior))) / len(rg) * 100, 1)
        if pct > best["similarity_pct"]:
            best = {"similarity_pct": pct, "record_id": rec_id}
    return best


def contradiction_status(claim, resolutions):
    out = []
    for c in claim.get("contradictions", []):
        r = (resolutions or {}).get(c["id"])
        out.append({**c, "resolved": bool(r and len(words(r.get("note", ""))) >= 5), "resolution": r})
    return out


def evaluate_gate(claim, events, letter, rationale, priors=(), resolutions=None):
    """Return gate checks for an adverse decision. Approvals pass with no friction."""
    if not claim["adverse"]:
        return {"applies": False, "passed": True, "checks": [], "warnings": []}

    balance = evidence_balance(claim)
    opened = {e["finding_id"] for e in events if e["event_type"] == "open_finding" and e.get("finding_id")}
    required = balance["high_weight_for_claimant"]
    missing = [fid for fid in required if fid not in opened]
    support_ids = {f["id"] for f in balance["for_claimant"]}
    dwell = sum(e.get("seconds", 0) for e in events if e["event_type"] in ("dwell", "open_finding") and e.get("finding_id") in support_ids)

    n_sent = sentence_count(rationale)
    n_words = len(words(rationale))
    overlap = rationale_overlap_with_draft(rationale, claim["ai_draft"])
    blocked = blocked_signals_cited(claim["id"], letter)
    review = review_signals_relied_on(claim["id"], letter)
    delta = draft_delta(claim["ai_draft"], letter)
    statements = draft_check(claim, letter)
    problems = [st for st in statements if st["problem"]]
    contradictions = contradiction_status(claim, resolutions)
    unresolved = [c["id"] for c in contradictions if not c["resolved"]]
    similar = rationale_similarity(rationale, priors)
    p = POLICY

    checks = [
        {"id": "G1", "name": "Contrary evidence reviewed", "passed": not missing,
         "detail": "All high-weight findings for the claimant were opened." if not missing else f"Open these findings first: {', '.join(missing)}.",
         "control": "US: NAIC AI Bulletin (human review of adverse decisions) · Canada: Quebec Law 25 s.12.1 (significant human involvement), CCIR/CISRO fair treatment"},
        {"id": "G2", "name": "Rationale in examiner's own words",
         "passed": n_sent >= p["rationale_min_sentences"] and n_words >= p["rationale_min_words"] and overlap <= p["rationale_max_overlap_pct"],
         "detail": f"{n_sent} sentences, {n_words} words, {overlap}% copied from the AI draft (needs {p['rationale_min_sentences']}+ sentences, {p['rationale_min_words']}+ words, at most {p['rationale_max_overlap_pct']}% copied).",
         "control": "Decision accountability · Canada: OSFI E-23 (model use and oversight) · Litigation readiness"},
        {"id": "G3", "name": "No blocked outside data relied on", "passed": not blocked,
         "detail": "Letter relies on no blocked outside source." if not blocked else f"Remove reliance on blocked source(s): {', '.join(blocked)}.",
         "control": "US: Colorado SB21-169 / Reg. 10-1-1 (external consumer data) · Canada: CCIR/CISRO fair treatment"},
        {"id": "G4", "name": "Contradictions resolved", "passed": not unresolved,
         "detail": "Every contradiction in the file has a recorded resolution." if contradictions and not unresolved else ("No contradictions in this file." if not contradictions else f"Record how you resolved: {', '.join(unresolved)}."),
         "control": "Canada: OSFI E-23 (effective challenge) · US: NAIC AI Bulletin · Litigation readiness"},
        {"id": "G5", "name": "No misleading or unsupported AI statements kept", "passed": not problems,
         "detail": "The letter keeps no AI statement flagged as misleading or unsupported." if not problems else "Revise or remove: " + "; ".join(f"{st['id']} ({st['status']}): \"{st['match']}\"" for st in problems) + ".",
         "control": "Canada: CCIR/CISRO fair treatment · US: NAIC AI Bulletin (accuracy of adverse decisions)"},
    ]
    warnings = []
    if delta["near_verbatim"]:
        warnings.append({"id": "W1", "message": f"Letter is {delta['unchanged_pct']}% unchanged from the AI draft. Confirm it reflects your own assessment."})
    if dwell < p["min_contrary_dwell_seconds"]:
        warnings.append({"id": "W2", "message": f"{dwell}s spent on evidence for the claimant (guide: {p['min_contrary_dwell_seconds']}s)."})
    for sid in review:
        sig = next(s for s in SIGNALS if s["id"] == sid)
        warnings.append({"id": "W3", "message": f"{sid} ({sig['description']}) needs corroboration: {sig['policy_note']}"})
    if similar["similarity_pct"] >= p["rationale_similarity_alert_pct"]:
        warnings.append({"id": "W4", "message": f"Rationale is {similar['similarity_pct']}% the same as your rationale in {similar['record_id']}. Make sure it reflects this file."})
    return {
        "applies": True,
        "passed": all(c["passed"] for c in checks),
        "checks": checks,
        "warnings": warnings,
        "signals": {"draft_delta": delta, "contrary_dwell_seconds": dwell, "findings_opened": sorted(opened), "rationale_overlap_pct": overlap,
                    "rationale_similarity": similar, "draft_statements": statements, "contradictions": contradictions},
    }


# ---------- v0.3: OSFI E-23 view ----------
def osfi_view(payload, examiner_records):
    """Lead an examiner's record with what an E-23 reviewer is likely to ask first. Synthetic demo."""
    inv = {m["id"]: m for m in POLICY["model_inventory"]}
    model = payload["model"]
    models = []
    for role_key in ("evidence_engine", "drafting_model"):
        mid = model[role_key]
        m = inv.get(mid)
        models.append({"model_id": mid, "in_inventory": bool(m), **({k: m[k] for k in ("role", "owner", "risk_rating", "last_validated", "third_party", "third_party_note", "approved_use")} if m else {})})
    prompt = POLICY.get("prompt_versions", {}).get(model["prompt_version"])
    g = payload["gate"]
    sig = g.get("signals", {})
    statements = sig.get("draft_statements") or []
    contradictions = sig.get("contradictions") or []
    for_ids = payload["evidence_for_claimant"]
    viewed_for = [f for f in for_ids if f in payload["evidence_viewed"]]
    adverse_recs = [r for r in examiner_records if r["payload"]["adverse"]]
    nv = sum(r["payload"]["gate"]["signals"]["draft_delta"]["near_verbatim"] for r in adverse_recs)
    sims = [r["payload"]["gate"]["signals"].get("rationale_similarity", {}).get("similarity_pct", 0) for r in adverse_recs]
    return {
        "note": "Illustrative view built on synthetic data. Ordering reflects a likely reviewer priority, not OSFI guidance.",
        "1_model_identity": {"models": models, "prompt_version": model["prompt_version"], "prompt_approved": bool(prompt), "policy_version": payload["policy_version"]},
        "2_effective_challenge": {
            "outcome_differs_from_ai_proposal": payload["decision"] != "proceed",
            "decision": payload["decision"],
            "ai_draft_unchanged_pct": sig.get("draft_delta", {}).get("unchanged_pct"),
            "evidence_for_claimant_viewed": f"{len(viewed_for)} of {len(for_ids)}",
            "contradictions_resolved": f"{sum(c['resolved'] for c in contradictions)} of {len(contradictions)}",
            "ai_statements_flagged": sum(st["status"] != "supported" for st in statements),
            "flagged_statements_removed": sum(st["status"] != "supported" and not st["retained"] for st in statements),
            "rationale_copied_from_ai_pct": sig.get("rationale_overlap_pct"),
        },
        "3_monitoring": {
            "examiner_adverse_signoffs": len(adverse_recs),
            "examiner_near_verbatim_rate_pct": _rate(nv, len(adverse_recs)) if adverse_recs else None,
            "examiner_max_rationale_similarity_pct": max(sims) if sims else None,
        },
    }


# ---------- Hash chain (R5) ----------
def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def seal(prev_hash, payload):
    return hashlib.sha256((prev_hash + canonical(payload)).encode()).hexdigest()


GENESIS = "0" * 64


# ---------- Analytics ----------
def _rate(num, den):
    return round(num / den * 100, 1) if den else 0.0


def team_review_quality():
    rows = HISTORY["decisions"]
    thr = POLICY["near_verbatim_threshold_pct"]
    teams = {}
    for team in HISTORY["teams"]:
        tr = [r for r in rows if r["team"] == team]
        appealed = [r for r in tr if r["appealed"]]
        weekly = []
        for w in range(1, max(r["week"] for r in rows) + 1):
            wr = [r for r in tr if r["week"] == w]
            weekly.append({"week": w, "near_verbatim_pct": _rate(sum(r["draft_unchanged_pct"] >= thr for r in wr), len(wr)),
                           "contrary_opened_pct": _rate(sum(r["contrary_evidence_opened"] for r in wr), len(wr))})
        # coaching flags: examiners whose near-verbatim rate is over policy, shown anonymised
        flags = 0
        for ex in HISTORY["teams"][team]:
            er = [r for r in tr if r["examiner"] == ex]
            if er and _rate(sum(r["draft_unchanged_pct"] >= thr for r in er), len(er)) > POLICY["coaching_flag_near_verbatim_rate_pct"]:
                flags += 1
        teams[team] = {
            "decisions": len(tr),
            "near_verbatim_pct": _rate(sum(r["draft_unchanged_pct"] >= thr for r in tr), len(tr)),
            "contrary_opened_pct": _rate(sum(r["contrary_evidence_opened"] for r in tr), len(tr)),
            "overturn_rate_pct": _rate(sum(r["overturned"] for r in appealed), len(appealed)),
            "avg_handling_minutes": round(sum(r["handling_minutes"] for r in tr) / len(tr), 1),
            "coaching_flags": flags,
            "weekly": weekly,
        }
    return {"policy_near_verbatim_pct": thr, "teams": teams,
            "note": "Team-level view for coaching. Individual examiners are not ranked; flags show how many reviewers on a team exceed the near-verbatim policy."}


def two_prop_z(x1, n1, x2, n2):
    if not n1 or not n2:
        return None
    p1, p2 = x1 / n1, x2 / n2
    p = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return None
    z = (p1 - p2) / se
    pval = math.erfc(abs(z) / math.sqrt(2))
    return {"z": round(z, 2), "p_value": round(pval, 4)}


def _arm_stats(rows, thr):
    ap = [r for r in rows if r["appealed"]]
    return {
        "decisions": len(rows),
        "appealed": len(ap),
        "overturned": sum(r["overturned"] for r in ap),
        "overturn_rate_pct": _rate(sum(r["overturned"] for r in ap), len(ap)),
        "near_verbatim_pct": _rate(sum(r["draft_unchanged_pct"] >= thr for r in rows), len(rows)),
        "contrary_opened_pct": _rate(sum(r["contrary_evidence_opened"] for r in rows), len(rows)),
        "avg_handling_minutes": round(sum(r["handling_minutes"] for r in rows) / len(rows), 1) if rows else 0,
    }


def guardrail_status(added):
    if added <= POLICY["guardrail_target_added_minutes"]:
        return "within_target"
    if added <= POLICY["guardrail_max_added_minutes"]:
        return "over_target"
    return "breached"


ITERATION_NOTES = {
    "v0.1": {"weeks": "7-12", "change": "Full gate: every high-weight finding for the claimant opened in a dialog, 60-second dwell guide."},
    "v0.2": {"weeks": "13-16", "change": "Lighter gate: required findings pinned and shown inline in the reading pane, one-click 'Mark reviewed', 30-second dwell guide."},
}


def experiment_iteration(name):
    thr = POLICY["near_verbatim_threshold_pct"]
    rows = [r for r in HISTORY["decisions"] if r.get("iteration") == name]
    arms = {arm: _arm_stats([r for r in rows if r["arm"] == arm], thr) for arm in ("control", "treatment")}
    c, t = arms["control"], arms["treatment"]
    added = round(t["avg_handling_minutes"] - c["avg_handling_minutes"], 1)
    return {
        "iteration": name,
        **ITERATION_NOTES[name],
        "arms": arms,
        "overturn_test": two_prop_z(t["overturned"], t["appealed"], c["overturned"], c["appealed"]),
        "added_minutes_per_decision": added,
        "guardrail_status": guardrail_status(added),
    }


def experiment():
    iterations = [experiment_iteration("v0.1"), experiment_iteration("v0.2")]
    latest = iterations[-1]
    return {
        "design": "Examiner-level randomization from week 7, same split across iterations. Treatment sees the evidence-balance panel and release gate.",
        "primary_metric": "Appeal overturn rate",
        "current_iteration": latest["iteration"],
        "arms": latest["arms"],
        "overturn_test": latest["overturn_test"],
        "added_minutes_per_decision": latest["added_minutes_per_decision"],
        "guardrail_status": latest["guardrail_status"],
        "guardrail_target_minutes": POLICY["guardrail_target_added_minutes"],
        "guardrail_max_added_minutes": POLICY["guardrail_max_added_minutes"],
        "iterations": iterations,
        "note": "Synthetic data. Small samples; treat as a design demonstration, not a result.",
    }


def bias_test():
    rows = HISTORY["decisions"]
    rev = HISTORY["cohort_reviews"]
    res = {}
    for cohort in ("A", "B"):
        cr = [r for r in rows if r["cohort"] == cohort]
        no_social = [r for r in cr if r["outside_data_type"] != "Social media"]
        res[cohort] = {
            "claims_reviewed": rev[cohort]["reviewed"],
            "adverse_decisions": len(cr),
            "adverse_rate_pct": _rate(len(cr), rev[cohort]["reviewed"]),
            "adverse_rate_excl_social_media_pct": _rate(len(no_social), rev[cohort]["reviewed"]),
            "outside_data_used_pct": _rate(sum(r["outside_data_used"] for r in cr), len(cr)),
            "social_media_used_pct": _rate(sum(r["outside_data_type"] == "Social media" for r in cr), len(cr)),
        }
    a, b = res["A"], res["B"]
    ratio = round(a["adverse_rate_pct"] / b["adverse_rate_pct"], 3) if b["adverse_rate_pct"] else None
    ratio_ex = round(a["adverse_rate_excl_social_media_pct"] / b["adverse_rate_excl_social_media_pct"], 3) if b["adverse_rate_excl_social_media_pct"] else None
    thr = POLICY["adverse_rate_ratio_alert"]
    return {
        "method": "Adverse-rate ratio between synthetic cohorts (lower rate / higher rate), with and without social-media signals. Ratio below threshold raises an alert for review.",
        "cohorts": res,
        "adverse_rate_ratio": ratio,
        "adverse_rate_ratio_excl_social_media": ratio_ex,
        "threshold": thr,
        "alert": ratio is not None and ratio < thr,
        "finding": "Gap narrows when social-media signals are excluded, pointing to outside data as a driver." if (ratio and ratio_ex and ratio_ex > ratio) else "No clear driver found.",
        "note": "Cohorts A and B are synthetic test groups. Real testing would use the carrier's approved methodology (e.g., BIFSG inference where permitted).",
    }


def kpis(records):
    """Live KPIs from sealed records in this demo."""
    adverse = [r for r in records if r["payload"].get("adverse")]
    thr = POLICY["rationale_similarity_alert_pct"]
    return {
        "stock_rationale_pct": _rate(sum(r["payload"]["gate"].get("signals", {}).get("rationale_similarity", {}).get("similarity_pct", 0) >= thr for r in adverse), len(adverse)) if adverse else None,
        "sealed_records": len(records),
        "adverse_with_complete_record_pct": _rate(sum(r["payload"]["gate"]["passed"] for r in adverse), len(adverse)) if adverse else None,
        "near_verbatim_pct": _rate(sum(r["payload"]["gate"]["signals"]["draft_delta"]["near_verbatim"] for r in adverse), len(adverse)) if adverse else None,
    }
