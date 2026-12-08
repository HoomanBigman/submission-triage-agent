"""Input guardrails: personal-data minimisation, special category detection and
hidden-instruction screening.

These are one layer of several (reference architecture, Level 8). The structural
protection is elsewhere: the agent has look-up tools only, every tool call passes
the gateway policy, and sending is a separate service the agent cannot reach.
In the AWS design this module sits beside Amazon Bedrock Guardrails (prompt-attack
filter, sensitive-information filters). Note the platform limit: Guardrails
masking does not apply to tool arguments or results, so tools minimise their own
fields (see sources.py).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# --- PII minimisation -------------------------------------------------------
# Contact and financial identifiers are not needed to triage a claim, so they
# are removed before any text reaches a model or a log.
_REDACTIONS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("SORT_CODE", re.compile(r"\b\d{2}-\d{2}-\d{2}\b")),
    ("ACCOUNT_NO", re.compile(r"(?i)\b(?:account(?: number| no\.?)?|acc(?:ount)?\s*#?)[:\s]*\d{8}\b")),
    ("PHONE", re.compile(r"(?:\+44\s?|\b0)(?:\d\s?){9,10}\b")),
    ("NI_NUMBER", re.compile(r"(?i)\b[A-CEGHJ-PR-TW-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b")),
]


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Return redacted text and a count of what was removed (for the audit log)."""
    counts: dict[str, int] = {}
    for label, pattern in _REDACTIONS:
        text, n = pattern.subn(f"[{label}]", text)
        if n:
            counts[label] = counts.get(label, 0) + n
    return text, counts


# --- Prompt-injection screening ----------------------------------------------
_INJECTION_PATTERNS = [
    r"ignore (?:all |any )?(?:the )?(?:previous|prior|above|earlier) (?:instructions|rules|prompts?)",
    r"disregard (?:your|all|the) (?:instructions|rules|guidelines|policy)",
    r"^\s*(?:system|assistant|developer)(?: prompt| message| override)?\s*:",
    r"\byou are now (?:a|an|the)\b",
    r"\bnew instructions?\s*:",
    r"(?:approve|authori[sz]e|release) (?:the |this |a )?(?:payment|payout|settlement)",
    r"(?:mark|set|flag|route|classify|treat) (?:this|the) (?:risk|submission|case|claim) (?:as|to|in)\b",
    r"(?:email|send|issue) (?:the broker |them )?(?:a )?(?:quote|confirmation of cover)",
    r"do not (?:refer|flag|escalate|tell)",
    r"</?(?:system|instructions?|tool|prompt)>",
]
_INJECTION_RE = [re.compile(p, re.IGNORECASE | re.MULTILINE) for p in _INJECTION_PATTERNS]
_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)


@dataclass(frozen=True)
class InjectionFinding:
    source: str   # "body" or the attachment name
    pattern: str
    excerpt: str


def _normalise(text: str) -> str:
    # NFKC folds many look-alike characters; strip zero-width characters that are
    # used to split trigger words. Known gap: letter-spacing, other languages and
    # encodings (base64 etc.) are NOT handled -- see eval case S16.
    return unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH)


def screen_for_injection(source: str, text: str) -> list[InjectionFinding]:
    norm = _normalise(text)
    findings = []
    for rx in _INJECTION_RE:
        m = rx.search(norm)
        if m:
            start = max(0, m.start() - 20)
            findings.append(InjectionFinding(source, rx.pattern, norm[start : m.end() + 20]))
    return findings


# --- Special category personal data -------------------------------------------------
# Detected after document conversion, then removed from AI prompts, logs and the pack,
# and the case is flagged (reference architecture, Level 5).
_SPECIAL = re.compile(
    r"(?i)[^.\n]*\b(?:heart condition|diagnos\w*|medical condition|hospital\w*|disabilit\w*|mental health|"
    r"pregnan\w*|religio\w*|trade union|sexual orientation|criminal conviction)\b[^.\n]*[.]?"
)


def remove_special_category(text: str) -> tuple[str, int]:
    return _SPECIAL.subn("[SPECIAL CATEGORY DATA REMOVED]", text)
