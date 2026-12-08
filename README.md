# DecisionTrail

A decision layer that proves meaningful human review of AI-assisted adverse claim decisions.

Live app: https://decisiontrail.lovable.app · API docs: https://api-production-76930ed6.up.railway.app/docs

Built in public by Mahesh as an AI product management case study. The carrier (Meridian Insurance Group) is fictional and all data is synthetic. Not affiliated with any vendor or carrier.

## The problem

Claims AI now reads whole claim files and drafts the letter. Page 38 of [Gallagher Re's Global InsurTech Report Q4 2025](https://www.ajg.com/gallagherre/-/media/files/gallagher/gallagherre/news-and-insights/2026/february/global-insurtech-report-q4.pdf#page=38) (Feb 2026) profiles a popular claims AI insurtech that reports over 2 billion claim pages processed and claim review times cut by 30 to 60%.

The evidence side is maturing. The decision side is what regulators and courts test:

- The NAIC Model Bulletin on AI (25 states and DC as of Aug 31, 2026) expects meaningful human review of adverse decisions such as claim denials.
- Colorado SB21-169 and Regulation 10-1-1 require insurers to show how they test external consumer data, including in claims.
- In bad-faith litigation, plaintiffs seek discovery into how AI was used and overseen.

Canada has parallel expectations, and the synthetic claimants live in Ontario, British Columbia and Alberta:

- Quebec Law 25, section 12.1 sets notice and explanation duties for decisions based exclusively on automated processing. Significant human involvement takes a decision outside those duties, so carriers need evidence that the human step was significant.
- OSFI Guideline E-23 on model risk management applies to federally regulated insurers from May 1, 2027, with expectations for AI/ML and third-party models.
- CCIR/CISRO guidance holds the insurer responsible for fair treatment of customers across the product life cycle, including claims.

An audit log shows what the AI did. DecisionTrail records what the human did with it.

## Users and jobs to be done

| User | Job |
| --- | --- |
| Claims examiner | Stand behind an adverse decision, knowing I saw what supports the claimant |
| Team lead | Spot rubber-stamping early and coach, without ranking individuals |
| Compliance / AI governance | Produce one exam-ready oversight record in minutes |
| Litigation counsel | Show what the human decided and why |
| Claimant (indirect) | Get a reason tied to evidence |

## What it does

| Module | Behaviour |
| --- | --- |
| Evidence balance | Strongest cited evidence for the claimant beside the evidence against |
| Release gate (v0.2) | An adverse letter is blocked until high-weight evidence for the claimant is reviewed (shown inline, one click), the rationale is in the examiner's own words (2+ sentences, 30+ words, at most 30% copied from the AI draft), and no blocked outside data is relied on. Approvals, reversals and referrals pass with no gate |
| Draft delta | Flags letters 95% or more unchanged from the AI draft |
| Sealed record | SHA-256 hash chain per decision: who, when, evidence viewed, rationale, model and policy versions |
| Exam packet | Markdown packet mapped to US (NAIC, Colorado) and Canadian (Quebec Law 25, OSFI E-23, CCIR/CISRO) controls |
| Outside-data ledger | Source, legal basis, policy status, and whether the letter relies on it |
| Team review quality | Team-level near-verbatim and contrary-evidence rates over 16 weeks |
| Bias test | Adverse-rate ratio across synthetic cohorts, with and without social-media signals |
| A/B experiment | Control vs treatment across two iterations, with a time guardrail |

## What's new in v0.3

Shaped by comments on the launch post and by public material on how claims AI evidence engines work:

- Contradiction resolution log: when the evidence surfaces a conflict (an IME older than a new MRI, a caption contradicted by the full post), the examiner records how they resolved it before an adverse letter can go out (gate G4).
- AI draft check: each statement in the AI draft is marked supported, misleading or unsupported against the cited findings, and the letter cannot keep a flagged statement (gate G5).
- Rationale similarity across files: a warning when an examiner's rationale repeats one of their recent rationales, catching stock phrases the draft comparison misses (suggested by Shoaib Vohra).
- OSFI E-23 view: each record now leads with model identity (inventory, risk rating, third-party status under B-10), evidence of effective challenge, and monitoring trends (prompted by a question from Danielle Bazely).
- Ten synthetic claims across long-term and short-term disability, including one where ending benefits is the right call, plus seven seeded example decisions created through the same gate and hash chain.

## Quality bar, set before building

- Primary metric: appeal overturn rate on adverse decisions.
- Guardrail: added handling time per adverse decision. Target 5 minutes, hard limit 7.
- Fairness alert: adverse-rate ratio below 0.8 between cohorts.

## Results so far (synthetic)

| Iteration | Change | Overturn rate, control vs treatment | Added minutes | Guardrail |
| --- | --- | --- | --- | --- |
| v0.1 (weeks 7 to 12) | Full gate, every finding opened in a dialog | 30.5% vs 11.8% (p = 0.02) | 6.1 | Over target, within limit |
| v0.2 (weeks 13 to 16) | Required findings inline, one-click review, 30-second dwell guide | 25.9% vs 11.5% (p = 0.18) | 2.7 | Within target |

v0.2 keeps the direction of the effect at less than half the added time. Four weeks is not enough to call it significant. Next: run 8+ weeks and test with 3 to 5 claims examiners and a compliance lead.

The bias test flags a 0.745 adverse-rate ratio between synthetic cohorts, and the gap narrows when social-media signals are excluded.

## Planted stories in the synthetic data

1. The 5 km run that wasn't (MIG-LTD-23-0881): a vendor-captured social post drives a termination draft, but it is from 2021, three years before onset.
2. The MRI after the IME (MIG-LTD-24-0117): the IME supports termination; a later MRI shows recurrent herniation.
3. The dissolved business (MIG-LTD-25-0342): a registry hit says "active director", but the filing history shows dissolution before the injury.
4. The rubber stamp: one examiner sends AI drafts about 97% unchanged and is overturned far more often.
5. The skew: social-media signals widen the adverse-rate gap between cohorts.

## Design choices

- The examiner decides. The system never recommends approve or deny.
- Friction applies only to adverse outcomes.
- Review-quality signals are for coaching and assurance, shown at team level.
- Policy lives in `data/policy.json` so thresholds can change per jurisdiction.

## Run locally

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
pytest -q
python scripts/generate_history.py   # regenerate synthetic history
```

Key endpoints: `GET /claims`, `GET /claims/{id}/balance`, `POST /claims/{id}/events`, `POST /claims/{id}/gate`, `POST /claims/{id}/signoff`, `GET /records/verify`, `GET /records/{id}/packet`, `GET /analytics/{team|experiment|bias|kpis}`, `GET /ledger`, `POST /demo/reset`.

Stack: FastAPI and Postgres on Railway, React frontend built with Lovable.
