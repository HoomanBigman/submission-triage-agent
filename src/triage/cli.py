"""Show the triage pack an underwriter would see.

    PYTHONPATH=src python -m triage.cli            # all synthetic submissions
    PYTHONPATH=src python -m triage.cli S02        # one submission, full pack as JSON
    PYTHONPATH=src python -m triage.cli --agent    # use the bounded agent for enrichment
"""
from __future__ import annotations

import argparse
import json

from .data import load_submissions
from .enrich import AgentEnricher
from .workflow import Workflow


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--agent", action="store_true")
    args = ap.parse_args()
    wf = Workflow(enricher=AgentEnricher() if args.agent else None)
    for sub in load_submissions():
        if args.ids and sub.submission_id not in args.ids:
            continue
        r = wf.run(sub)
        if args.ids:
            print(json.dumps({"state": r.state.value, "exceptions": [(e.value, m) for e, m in r.exceptions],
                              "pack": r.pack, "draft_request": r.draft_request}, indent=2, default=str))
        else:
            outcome = r.assessment.outcome.value if r.assessment else "-"
            why = "; ".join(m for _, m in r.exceptions) or ", ".join(c.section_id for c in (r.assessment.referrals if r.assessment else []))
            print(f"{sub.submission_id}  {r.state.value:<18} {outcome:<16} {why}")


if __name__ == "__main__":
    main()
