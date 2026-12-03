# DecisionTrail

**A decision layer that proves meaningful human review of AI-assisted adverse claim decisions.**

AI claims platforms now read whole claim files, cite evidence to the page and draft denial letters. Regulators (the NAIC AI Model Bulletin, Colorado SB21-169 / Regulation 10-1-1) and courts increasingly ask a different question: *did a human really review this decision?* DecisionTrail answers it.

Built in public by Mahesh as an AI product management case study. All data is synthetic, for the fictional **Meridian Insurance Group**. Not affiliated with any vendor or carrier.

**Live app:** https://decisiontrail.lovable.app · **API:** https://api-production-76930ed6.up.railway.app/docs

## What it does

| Module | What it does |
| --- | --- |
| Evidence balance | Puts the strongest cited evidence *for* the claimant beside the evidence against, before an adverse letter goes out |
| Release gate | Blocks an adverse decision until high-weight contrary evidence is opened, the rationale is in the examiner's own words, and no blocked outside data is relied on |
| Draft delta | Measures how much of the AI draft survives into the final letter; flags near-verbatim acceptance |
| Decision record | Seals each decision into a SHA-256 hash chain: who, when, evidence viewed, rationale, models, policy version |
| Outside-data ledger | Logs each external signal's source, legal basis and policy status, and whether the letter relies on it |
| Exam packet | One-click Markdown packet mapped to NAIC and Colorado controls |
| Team review quality | Team-level near-verbatim and contrary-evidence rates for coaching (no individual ranking) |
| Bias test | Adverse-rate ratio across synthetic cohorts, with and without social-media signals |
| A/B experiment | Control vs evidence-balance treatment: overturn rate, near-verbatim rate, handling-time guardrail |

## Planted stories in the synthetic data

1. **The 5 km run that wasn't** (MIG-LTD-23-0881): a vendor-captured social post drives a termination draft, but the post is from 2021, three years before onset.
2. **The MRI after the IME** (MIG-LTD-24-0117): the IME supports termination, but a later MRI shows recurrent herniation.
3. **The dissolved business** (MIG-LTD-25-0342): a registry hit says "active director", but the filing history shows dissolution before the injury.
4. **The rubber stamp**: one examiner accepts AI drafts ~97% unchanged and is overturned on appeal far more often.
5. **The skew**: social-media signals widen the adverse-rate gap between cohorts.

## API

FastAPI. Run locally:

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
pytest -q
```

Key endpoints: `GET /claims`, `GET /claims/{id}/balance`, `POST /claims/{id}/events`, `POST /claims/{id}/gate`, `POST /claims/{id}/signoff`, `GET /records/verify`, `GET /records/{id}/packet`, `GET /analytics/{team|experiment|bias|kpis}`, `GET /ledger`, `POST /demo/reset`. Full docs at `/docs`.

Uses Postgres via `DATABASE_URL` (falls back to SQLite).
