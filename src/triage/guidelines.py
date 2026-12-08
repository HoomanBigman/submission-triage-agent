"""Versioned underwriting guidelines with hybrid search.

Stand-in for Bedrock Knowledge Bases on OpenSearch Serverless with hybrid search
(exact keyword + meaning-based). Here "meaning" is a curated synonym map owned by
underwriting; in the target design it is vector similarity. Sections are split by
guideline section so every citation names a rule.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"[a-z]+", s.lower())) - {"and", "the", "in", "our", "we", "a", "of", "to", "or", "any", "at"}


class Guidelines:
    def __init__(self, path: Path = DATA / "guidelines.json"):
        d = json.loads(Path(path).read_text())
        self.version = d["version"]
        self.sections = {s["id"]: s for s in d["sections"]}
        # longest phrase first, so "bakery shop" wins over "shop"
        self.synonyms = dict(sorted(d["synonyms"].items(), key=lambda kv: -len(kv[0])))

    def canonical_terms(self, text: str) -> list[str]:
        """Trade terms found in free text: exact guideline terms first, then synonyms."""
        t = " " + re.sub(r"[^a-z ]", " ", text.lower()) + " "
        found = []
        all_terms = sorted({term for s in self.sections.values() for term in s["trades"]}, key=len, reverse=True)
        for term in all_terms:
            if f" {term} " in t:
                found.append(term)
                t = t.replace(f" {term} ", " ")
        for phrase, term in self.synonyms.items():
            if f" {phrase} " in t and term not in found:
                found.append(term)
                t = t.replace(f" {phrase} ", " ")
        return found

    def search(self, query: str, k: int = 3) -> list[dict]:
        q_tokens = _tokens(query)
        q_terms = set(self.canonical_terms(query))
        scored = []
        for s in self.sections.values():
            keyword = len(q_tokens & _tokens(s["text"] + " " + s["title"])) / (len(q_tokens) or 1)
            meaning = 1.0 if q_terms & set(s["trades"]) else 0.0
            score = 0.5 * keyword + 1.0 * meaning
            if score > 0:
                scored.append((score, s["id"]))
        return [self.sections[i] for _, i in sorted(scored, key=lambda x: (-x[0], x[1]))[:k]]

    def is_current(self, section_id: str, version: str) -> bool:
        return section_id in self.sections and version == self.version
