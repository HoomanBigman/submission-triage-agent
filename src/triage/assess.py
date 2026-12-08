"""Step 6, Assess: a fixed pipeline, no open-ended loop.

    Rules (referrals, deterministic) -> Retrieve (hybrid) -> Evaluate (one model call) -> Verify citations

Mandatory referral rules are decided here in code, never by a model. The single
model call only matches the trade description to an appetite section; its answer is
accepted only if the cited section exists, is the current version and actually
contains the matched trade. Otherwise the case goes to a person.
"""
from __future__ import annotations

from typing import Protocol

from .guidelines import Guidelines
from .models import Assessment, Citation, Exception_, Outcome, RiskRecord

LOCATION_REFER_GBP = 5_000_000   # REF-2.1
LOCATION_MAX_GBP = 10_000_000    # APP-1.3
CLAIMS_REFER = 3                 # REF-2.2
FLOOD_REFER = 4                  # REF-2.3
NON_STANDARD = ("thatch", "timber")


class TradeEvaluator(Protocol):
    def evaluate(self, trade: str, sections: list[dict]) -> dict | None:
        """Return {"section_id", "matched_trade"} or None. One model call in the target design."""


class OfflineTradeEvaluator:
    def __init__(self, g: Guidelines):
        self.g = g

    def evaluate(self, trade, sections):
        terms = self.g.canonical_terms(trade)
        for sec in sections:
            for term in terms:
                if term in sec["trades"]:
                    return {"section_id": sec["id"], "matched_trade": term}
        return None


def referral_rules(rec: RiskRecord, enrich: dict, version: str) -> tuple[list[Citation], list[Citation]]:
    """Returns (referrals, out-of-appetite citations). Pure code, fully testable."""
    refs, outs = [], []
    for f in rec.all("location"):
        tsi = f.value["buildings"] + f.value["contents"]
        if tsi > LOCATION_MAX_GBP:
            outs.append(Citation("APP-1.3", version, f"{f.value['name']} sum insured £{tsi:,} ({f.source.cite()})"))
        elif tsi > LOCATION_REFER_GBP:
            refs.append(Citation("REF-2.1", version, f"{f.value['name']} sum insured £{tsi:,} ({f.source.cite()})"))
    declared = rec.value("claims_count_5y", 0) or 0
    internal = enrich["internal_claims_5y"].value if "internal_claims_5y" in enrich else 0
    if max(declared, internal) >= CLAIMS_REFER:
        which = "our records" if internal > declared else "broker loss history"
        refs.append(Citation("REF-2.2", version, f"{max(declared, internal)} claims in 5 years ({which}; broker declared {declared})"))
    for key, fact in enrich.items():
        if key.startswith("flood_score:") and (fact.value or 0) >= FLOOD_REFER:
            refs.append(Citation("REF-2.3", version, f"flood score {fact.value} at {key.split(':', 1)[1]} (peril data)"))
    cooking = str(rec.value("cooking", "")).lower()
    if "deep-fat" in cooking or "deep fat" in cooking:
        refs.append(Citation("REF-2.4", version, f"commercial cooking: {cooking} ({rec.get('cooking').source.cite()})"))
    construction = str(rec.value("construction", "")).lower()
    if any(w in construction for w in NON_STANDARD):
        refs.append(Citation("REF-2.5", version, f"construction: {construction}"))
    return refs, outs


def assess(rec: RiskRecord, enrich: dict, g: Guidelines, evaluator: TradeEvaluator) -> tuple[Assessment | None, list]:
    refs, outs = referral_rules(rec, enrich, g.version)
    trade = str(rec.value("trade", ""))
    retrieved = g.search(trade)
    answer = evaluator.evaluate(trade, retrieved)
    # Verify: the citation must exist, be current, and support the conclusion.
    if not answer:
        return None, [(Exception_.MISSING_OR_INVALID_CITATION, f"no guideline section supports a view on trade '{trade}'")]
    sec = g.sections.get(answer["section_id"])
    if not sec or not g.is_current(answer["section_id"], g.version) or answer["matched_trade"] not in sec["trades"]:
        return None, [(Exception_.MISSING_OR_INVALID_CITATION, f"citation {answer} does not support the conclusion")]
    trade_cite = Citation(sec["id"], g.version, f"trade '{trade}' matches '{answer['matched_trade']}'")
    if sec["id"] == "APP-1.2" or outs:
        outcome = Outcome.OUT
    elif refs:
        outcome = Outcome.REFER
    else:
        outcome = Outcome.IN
    return Assessment(outcome, refs, [trade_cite] + outs), []
