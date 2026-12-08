"""Domain types. Standard library only, so the proof of concept runs anywhere."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Outcome(str, Enum):
    """Recommended appetite outcome. A recommendation only: the underwriter decides."""

    IN = "IN_APPETITE"
    REFER = "REFER"
    OUT = "OUT_OF_APPETITE"


class CaseState(str, Enum):
    PACK_READY = "PACK_READY"                # triage pack waiting for underwriter review
    AWAITING_APPROVAL = "AWAITING_APPROVAL"  # pack ready and a broker request drafted for approval
    MANUAL_QUEUE = "MANUAL_QUEUE"            # exception: a person takes over, nothing is guessed


class Exception_(str, Enum):
    """Rule-based triggers that send a case to a person."""

    FAILED_VALIDATION = "FAILED_VALIDATION"
    MISSING_OR_INVALID_CITATION = "MISSING_OR_INVALID_CITATION"
    CONFLICTING_DATA = "CONFLICTING_DATA"
    BUDGET_BREACH = "BUDGET_BREACH"
    SAFETY_FILTER = "SAFETY_FILTER"
    ENTITY_MISMATCH = "ENTITY_MISMATCH"
    SANCTIONS_REFERRAL = "SANCTIONS_REFERRAL"
    KILL_SWITCH = "KILL_SWITCH"


class CustomerCategory(str, Enum):
    """FCA SME watershed. Uncertain cases are treated as in scope of Consumer Duty."""

    MICRO = "MICRO"
    SMALL = "SMALL"
    LARGER = "LARGER"
    UNCERTAIN = "UNCERTAIN_TREATED_IN_SCOPE"


@dataclass(frozen=True)
class Document:
    name: str
    text: str  # already converted to text (Bedrock Data Automation in the target design)


@dataclass(frozen=True)
class Submission:
    submission_id: str
    received_on: str
    broker_email: str
    subject: str
    documents: tuple[Document, ...]


@dataclass(frozen=True)
class Source:
    """Provenance: where a fact came from and what produced it."""

    origin: str        # document name, or tool name for looked-up facts
    location: str      # line number, row, or query
    produced_by: str   # extraction step + extractor version, or tool name

    def cite(self) -> str:
        return f"{self.origin} {self.location}"


@dataclass(frozen=True)
class Fact:
    value: object
    source: Source


@dataclass
class RiskRecord:
    """Structured record built by extraction. Every value carries its source."""

    facts: dict[str, list[Fact]] = field(default_factory=dict)

    def add(self, name: str, value: object, source: Source) -> None:
        self.facts.setdefault(name, []).append(Fact(value, source))

    def get(self, name: str) -> Fact | None:
        vals = self.facts.get(name)
        return vals[0] if vals else None

    def value(self, name: str, default=None):
        f = self.get(name)
        return f.value if f else default

    def all(self, name: str) -> list[Fact]:
        return self.facts.get(name, [])


@dataclass(frozen=True)
class Citation:
    section_id: str
    guideline_version: str
    reason: str


@dataclass
class Assessment:
    outcome: Outcome
    referrals: list[Citation]
    citations: list[Citation]
    notes: list[str] = field(default_factory=list)


@dataclass
class CaseResult:
    case_id: str
    submission_hash: str
    state: CaseState
    exceptions: list[tuple[Exception_, str]]
    record: RiskRecord
    enrichment: dict[str, Fact]
    assessment: Assessment | None
    customer_category: CustomerCategory | None
    pack: dict | None
    draft_request: str | None
    missing: list[str]
    flags: list[str]
    trace: list[dict]
