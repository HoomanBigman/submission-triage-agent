"""Load synthetic submissions."""
from __future__ import annotations

import json
from pathlib import Path

from .models import Document, Submission

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


def load_submissions(path: Path = DATA / "submissions.json") -> list[Submission]:
    return [Submission(s["submission_id"], s["received_on"], s["broker_email"], s["subject"],
                       tuple(Document(d["name"], d["text"]) for d in s["documents"]))
            for s in json.loads(Path(path).read_text())]
