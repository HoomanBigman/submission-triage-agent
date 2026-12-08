"""Synthetic stand-ins for the external and internal systems (reference architecture, Level 3).

Each tool returns only the fields the step needs (data minimisation is done in the
tools, because Bedrock Guardrails masking does not cover tool arguments or results).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"


def norm_name(name: str) -> str:
    n = name.lower().replace("limited", "ltd").replace("&", "and")
    n = re.sub(r"[^a-z0-9 ]", "", n)
    return " ".join(n.split())


class Sources:
    def __init__(self, path: Path = DATA / "sources.json"):
        d = json.loads(Path(path).read_text())
        self.companies = d["companies"]
        self.perils = d["perils"]
        self.policies = d["policies"]
        self.claims = d["claims"]
        self.sanctions = d["sanctions"]

    # --- look-up tools (read-only) ------------------------------------------------
    def company_lookup(self, name: str | None = None, number: str | None = None, postcode: str | None = None) -> list[dict]:
        hits = self.companies
        if number:
            hits = [c for c in hits if c["company_number"] == number]
        if name:
            hits = [c for c in hits if norm_name(c["name"]) == norm_name(name)]
        if postcode:
            hits = [c for c in hits if c["postcode"] == postcode]
        return [{"company_number": c["company_number"], "name": c["name"], "status": c["status"]} for c in hits]

    def peril_by_postcode(self, postcode: str) -> dict:
        return {"postcode": postcode, "flood_score": self.perils.get(postcode)}

    def policy_search(self, company_number: str) -> list[dict]:
        return [{"policy_id": p["policy_id"], "line": p["line"], "status": p["status"]}
                for p in self.policies if p["company_number"] == company_number]

    def claims_summary(self, policy_id: str) -> dict:
        c = self.claims.get(policy_id, {"count_5y": 0, "total_5y": 0})
        return {"policy_id": policy_id, "count_5y": c["count_5y"], "total_5y": c["total_5y"]}  # summary only, no narratives

    # --- existing sanctions service (the system consumes its result, never replaces it) ---
    def sanctions_result(self, legal_name: str) -> str:
        return self.sanctions.get(legal_name, "clear")
