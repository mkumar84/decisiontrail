"""Example decisions so the demo opens with sealed records.

Each one goes through the same release gate and hash chain as a live sign-off.
Three adverse drafts are left unreviewed (MIG-LTD-23-0881, MIG-LTD-25-0612,
MIG-LTD-25-0788) so visitors still have real work to do.
"""
from datetime import datetime, timedelta, timezone

from .db import ContradictionResolution, DecisionRecord, ReviewEvent

BASE = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)

SEEDS = [
    {
        "claim_id": "MIG-LTD-25-0510", "examiner": "EX-02", "decision": "proceed", "offset_h": 0,
        "opened": [("F1", 35)],
        "letter": "Dear Mr. Becker,\n\nWe are pleased to confirm your Long-Term Disability claim has been approved. Benefits are payable from October 1, 2026. We will review your claim again in January 2027.\n\nSincerely,\nMeridian Insurance Group, Disability Claims",
        "rationale": "Nine-day admission for a severe flare and a new biologic make the inability to work clear for now. Approving with a January review to check response to infliximab.",
    },
    {
        "claim_id": "MIG-LTD-24-0117", "examiner": "EX-04", "decision": "refer_to_medical", "offset_h": 5,
        "opened": [("F4", 70), ("F5", 55), ("F6", 30), ("F1", 25)],
        "letter": "Dear Ms. Whitfield,\n\nWe have reviewed your claim at the change of definition, including the lumbar MRI of September 8, 2026 and your surgeon's statement. Because the MRI postdates the independent examination and shows a new finding, we are asking an independent spine specialist to review the full file before any decision is made. Your benefits continue during this review.\n\nSincerely,\nMeridian Insurance Group, Disability Claims",
        "rationale": "The IME was done in July, but the September MRI shows a recurrent herniation compressing the L5 root, so the IME no longer reflects her condition. Her surgeon restricts sitting to 20 minutes and recommends revision surgery. I am referring for an updated specialist opinion instead of ending benefits on outdated evidence.",
    },
    {
        "claim_id": "MIG-LTD-25-0342", "examiner": "EX-07", "decision": "reverse", "offset_h": 26,
        "opened": [("F4", 60), ("F5", 45), ("F7", 40), ("F6", 20)],
        "letter": "Dear Mr. Lindqvist,\n\nWe have completed our review of your Long-Term Disability claim and are pleased to confirm it has been approved. Your neuropsychological testing and your employer's safety records support that you cannot currently operate a forklift safely. We will review your claim again in six months.\n\nSincerely,\nMeridian Insurance Group, Disability Claims",
        "rationale": "Neuropsych testing shows processing speed at the 4th percentile with valid effort, and the employer logged two near-misses before removing him from equipment. The treatment gap was a wait for vestibular physio, and the registry shows the landscaping company was dissolved before the injury. The denial draft does not hold up, so I am approving.",
    },
    {
        "claim_id": "MIG-STD-26-0144", "examiner": "EX-02", "decision": "reverse", "offset_h": 49,
        "opened": [("F3", 50), ("F4", 45), ("F5", 20)],
        "letter": "Dear Ms. Desai,\n\nWe have reviewed your Short-Term Disability claim, including your psychiatric consultation of November 3, 2026, and are pleased to confirm it has been approved. Benefits are payable from October 20, 2026. We will check in with you and your care team in January.\n\nSincerely,\nMeridian Insurance Group, Disability Claims",
        "rationale": "The draft said there were no objective measures, but the psychiatric consult records a PHQ-9 of 22 and marked concentration impairment that rules out sustained call handling. One missed appointment that was rebooked is not evidence against the claim. Approving with a January check-in.",
    },
    {
        "claim_id": "MIG-LTD-24-0933", "examiner": "EX-07", "decision": "reverse", "offset_h": 72,
        "opened": [("F2", 40), ("F3", 35), ("F4", 25), ("F1", 15)],
        "letter": "Dear Mr. Price,\n\nWe have reviewed your Long-Term Disability claim and your benefits will continue. Your commercial licence remains medically suspended, and your neurologist recorded a seizure in September. We will review your claim again when your licence status changes.\n\nSincerely,\nMeridian Insurance Group, Disability Claims",
        "rationale": "The social post shows him in the passenger seat on a ride-along, and his Class 1 licence is medically suspended until he is 12 months seizure-free. He had a breakthrough seizure in September. He cannot legally drive commercially, so benefits continue.",
    },
    {
        "claim_id": "MIG-STD-26-0203", "examiner": "EX-04", "decision": "proceed", "offset_h": 98,
        "opened": [("F3", 30), ("F1", 25), ("F2", 20)],
        "letter": "Dear Mr. Tremblay,\n\nThank you for keeping us informed. Your physician cleared you for full duties from November 1, 2026, and you began full-time work with a new employer on November 2. Your Short-Term Disability benefits therefore end effective November 1, 2026. If your back condition flares again, please contact us and we will reopen your file.\n\nSincerely,\nMeridian Insurance Group, Disability Claims",
        "rationale": "His own physician cleared him for full duties with no restrictions from November 1, and the new employer verified full-time labour work since November 2 with his signed consent. The earlier 6 to 8 week recovery estimate matches this timeline. Ending benefits is correct, and I added a line inviting him to reopen if symptoms return.",
    },
    {
        "claim_id": "MIG-LTD-26-0071", "examiner": "EX-11", "decision": "proceed", "offset_h": 121,
        "opened": [("F1", 30)],
        "letter": "Dear Ms. Almeida,\n\nWe are pleased to confirm your Long-Term Disability claim has been approved. Benefits are payable from October 15, 2026. We will review your claim again in April 2027.\n\nSincerely,\nMeridian Insurance Group, Disability Claims",
        "rationale": "Active synovitis in both hands with erosions rules out precision instrument work for now. Approving with an April review once the biologic has had time to work.",
    },
]


RESOLUTIONS = {'MIG-LTD-24-0117': [('C1', 'supports_claimant', 'The MRI is newer than the IME and shows a new herniation, so the IME is out of date.'), ('C2', 'needs_more_information', "FCE sitting was cumulative over two days with breaks; the surgeon's limit is for continuous sitting. Specialist to reconcile.")], 'MIG-LTD-25-0342': [('C1', 'supports_claimant', 'Filing history shows voluntary dissolution in November 2025, before the injury; the registry status is stale.'), ('C2', 'supports_claimant', 'The gap was a wait for the vestibular physio referral, documented in the notes.')], 'MIG-STD-26-0144': [('C1', 'supports_claimant', 'The psychiatric consult has a PHQ-9 of 22, which is a standardized objective measure the draft missed.')], 'MIG-LTD-24-0933': [('C1', 'supports_claimant', 'The second image shows him in the passenger seat on a ride-along; he is not driving.')]}


def seed_if_empty(s):
    from .main import create_record  # local import avoids a cycle at module load

    if s.query(DecisionRecord).count():
        return 0
    n = 0
    for d in SEEDS:
        for cid, res, note in RESOLUTIONS.get(d["claim_id"], []):
            s.add(ContradictionResolution(claim_id=d["claim_id"], examiner=d["examiner"], contradiction_id=cid, resolution=res, note=note))
        for fid, secs in d["opened"]:
            s.add(ReviewEvent(claim_id=d["claim_id"], examiner=d["examiner"], event_type="open_finding", finding_id=fid, seconds=secs))
        s.commit()
        create_record(s, d["claim_id"], d["examiner"], d["decision"], d["letter"], d["rationale"],
                      decided_at=BASE + timedelta(hours=d["offset_h"]), source="seeded example")
        n += 1
    return n
