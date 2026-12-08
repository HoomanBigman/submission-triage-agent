"""Write-once audit trail. Stand-in for S3 with Object Lock plus CloudTrail.

Each entry is chained to the previous one by hash, so any later change is detectable.
Entries hold identifiers, hashes, versions and decisions, not document text.
"""
from __future__ import annotations

import hashlib
import json


class AuditLog:
    def __init__(self) -> None:
        self.entries: list[dict] = []

    def write(self, case_id: str, step: str, **detail) -> None:
        prev = self.entries[-1]["hash"] if self.entries else "genesis"
        body = {"case_id": case_id, "step": step, **detail, "prev": prev}
        body["hash"] = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
        self.entries.append(body)

    def verify(self) -> bool:
        prev = "genesis"
        for e in self.entries:
            body = {k: v for k, v in e.items() if k != "hash"}
            if body["prev"] != prev or hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest() != e["hash"]:
                return False
            prev = e["hash"]
        return True
