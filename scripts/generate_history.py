"""Generate a synthetic history of adverse LTD decisions for DecisionTrail analytics.

Planted story arcs (all synthetic):
  1. Rubber-stamp pattern: examiner EX-07 accepts AI drafts nearly verbatim and rarely
     opens contrary evidence; their decisions are overturned on appeal more often.
  2. Outside-data skew: decisions that relied on social media signals hit cohort B
     (a synthetic test cohort) harder, creating an adverse-rate gap.
  3. A/B experiment, two iterations on the same examiner split:
     v0.1 (weeks 7-12): full gate. Cuts overturns but adds ~6 minutes per decision,
       over the 5-minute target.
     v0.2 (weeks 13-16): lighter gate. Only high-weight evidence for the claimant is
       required, shown inline in the reading pane. Keeps most of the benefit at ~4 minutes.
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

random.seed(1169)

TEAMS = {
    "Team North": ["EX-01", "EX-02", "EX-03", "EX-04"],
    "Team Central": ["EX-05", "EX-06", "EX-07", "EX-08"],
    "Team West": ["EX-09", "EX-10", "EX-11", "EX-12"],
}
TREATMENT = {"EX-01", "EX-03", "EX-05", "EX-08", "EX-09", "EX-11"}
START = date(2026, 8, 31)  # Monday, week 1
WEEKS = 16
ACTIONS = ["Denial", "Termination", "Termination at change of definition"]


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


rows = []
n = 0
for week in range(1, WEEKS + 1):
    for team, examiners in TEAMS.items():
        for ex in examiners:
            for _ in range(random.randint(3, 5)):
                n += 1
                in_experiment = week >= 7
                iteration = None if not in_experiment else ("v0.1" if week <= 12 else "v0.2")
                arm = "treatment" if (in_experiment and ex in TREATMENT) else "control"
                cohort = random.choices(["A", "B"], weights=[0.55, 0.45])[0]
                outside = random.random() < (0.38 if cohort == "B" else 0.22)
                outside_type = None
                if outside:
                    outside_type = random.choices(
                        ["Social media", "Public registry", "Surveillance"],
                        weights=[0.5, 0.2, 0.3],
                    )[0]

                stamp = ex == "EX-07"
                if arm == "treatment" and iteration == "v0.2":
                    unchanged = clamp(random.gauss(0.75, 0.11), 0.25, 0.97)
                    contrary_opened = random.random() < 0.98
                    minutes = clamp(random.gauss(28.8, 6), 12, 60)
                elif arm == "treatment":
                    unchanged = clamp(random.gauss(0.72, 0.12), 0.25, 0.97)
                    contrary_opened = random.random() < 0.97
                    minutes = clamp(random.gauss(31, 7), 12, 60)
                elif stamp:
                    unchanged = clamp(random.gauss(0.975, 0.015), 0.9, 1.0)
                    contrary_opened = random.random() < 0.25
                    minutes = clamp(random.gauss(14, 4), 6, 30)
                else:
                    unchanged = clamp(random.gauss(0.86, 0.09), 0.35, 1.0)
                    contrary_opened = random.random() < 0.62
                    minutes = clamp(random.gauss(27, 7), 10, 60)

                appealed = random.random() < 0.34
                p_over = 0.16
                if not contrary_opened:
                    p_over += 0.14
                if unchanged > 0.95:
                    p_over += 0.08
                if outside_type == "Social media":
                    p_over += 0.10
                if arm == "treatment":
                    p_over -= 0.05 if iteration == "v0.1" else 0.04
                overturned = appealed and random.random() < clamp(p_over, 0.02, 0.9)

                d = START + timedelta(weeks=week - 1, days=random.randint(0, 4))
                rows.append({
                    "decision_id": f"HX-{n:04d}",
                    "week": week,
                    "date": d.isoformat(),
                    "team": team,
                    "examiner": ex,
                    "arm": arm,
                    "in_experiment": in_experiment,
                    "iteration": iteration,
                    "action": random.choice(ACTIONS),
                    "cohort": cohort,
                    "outside_data_used": outside,
                    "outside_data_type": outside_type,
                    "draft_unchanged_pct": round(unchanged * 100, 1),
                    "contrary_evidence_opened": contrary_opened,
                    "handling_minutes": round(minutes, 1),
                    "appealed": appealed,
                    "overturned": overturned,
                })

# Reviewed-but-not-adverse counts per cohort for adverse-rate testing
reviews = {"A": {"reviewed": 0, "adverse": 0}, "B": {"reviewed": 0, "adverse": 0}}
for r in rows:
    reviews[r["cohort"]]["adverse"] += 1
reviews["A"]["reviewed"] = int(reviews["A"]["adverse"] / 0.19)
reviews["B"]["reviewed"] = int(reviews["B"]["adverse"] / 0.255)

out = {
    "note": "Synthetic decision history for Meridian Insurance Group (fictional). Cohorts A and B are synthetic test groups for bias testing, not real demographic data.",
    "teams": TEAMS,
    "experiment": {"start_week": 7, "iterations": {"v0.1": [7, 12], "v0.2": [13, 16]}, "treatment_examiners": sorted(TREATMENT)},
    "cohort_reviews": reviews,
    "decisions": rows,
}
Path(__file__).resolve().parent.parent.joinpath("data", "history.json").write_text(json.dumps(out, indent=1))
print(f"wrote {len(rows)} decisions")
