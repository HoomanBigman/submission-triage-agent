"""Step 7, Draft: the one-page triage pack and any missing-information request.

Templates only. In the target design the summary paragraph is one model call with a
fixed template; every statement still carries the source it came from. Drafts cannot
be sent from here: only the send service can send, after underwriter approval.
"""
from __future__ import annotations

from .models import Assessment, CustomerCategory, Fact, Outcome, RiskRecord
from .validate import consumer_duty_in_scope

PRIORITY = {Outcome.IN: "high", Outcome.REFER: "normal", Outcome.OUT: "low", None: "normal"}


def _fact(f: Fact | None) -> dict | None:
    return None if f is None else {"value": f.value, "source": f.source.cite(), "produced_by": f.source.produced_by}


def triage_pack(case_id: str, rec: RiskRecord, enrich: dict, assessment: Assessment | None,
                category: CustomerCategory, missing: list[str], flags: list[str]) -> dict:
    return {
        "case_id": case_id,
        "decision": "UNDERWRITER DECIDES. This pack is a recommendation with evidence.",
        "insured": _fact(rec.get("legal_name")),
        "trade": _fact(rec.get("trade")),
        "customer_category": category.value,
        "consumer_duty_in_scope": consumer_duty_in_scope(category),
        "locations": [_fact(f) for f in rec.all("location")],
        "claims_5y_declared": _fact(rec.get("claims_count_5y")),
        "enrichment": {k: _fact(v) for k, v in sorted(enrich.items())},
        "recommended_outcome": assessment.outcome.value if assessment else None,
        "citations": [vars(c) for c in assessment.citations] if assessment else [],
        "referrals": [vars(c) for c in assessment.referrals] if assessment else [],
        "gaps": missing,
        "flags": flags,
        "suggested_priority": PRIORITY[assessment.outcome if assessment else None],
    }


def missing_info_request(insured: str | None, missing: list[str]) -> str:
    items = "\n".join(f"  - {m}" for m in missing)
    return (f"Subject: Further information needed: {insured or 'your recent submission'}\n\n"
            "Thank you for the submission. Before we can review it we need:\n"
            f"{items}\n\nPlease reply to this email with the details.\n"
            "[DRAFT: requires underwriter approval; sent only by the send service]")
