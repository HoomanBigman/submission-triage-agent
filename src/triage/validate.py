"""Step 3, Validate: required fields, consistency between documents, customer category.

Deterministic. Missing information becomes a drafted request to the broker (after
underwriter approval); inconsistent critical data goes to a person.
"""
from __future__ import annotations

import re

from .models import CustomerCategory, Exception_, RiskRecord

UK_POSTCODE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}$")
CONFLICT_TOLERANCE = 0.02         # documents may differ by rounding, not more. [to agree with underwriting]
MICRO_TURNOVER_GBP = 1_700_000    # EUR 2m converted; conversion rule [to agree with Compliance]
SMALL_TURNOVER_GBP = 6_500_000
SMALL_EMPLOYEES = 50
MICRO_EMPLOYEES = 10

REQUIRED = {  # INF-3.1 minimum information
    "legal_name": "the insured's legal name",
    "trade": "the trade or business description",
    "postcode": "the risk address postcode",
    "location": "buildings and/or contents sum insured for each location (schedule of values)",
    "claims_count_5y": "five years' claims history",
}


def missing_fields(rec: RiskRecord) -> list[str]:
    return [desc for f, desc in REQUIRED.items() if not rec.all(f)]


def check(rec: RiskRecord) -> list[tuple[Exception_, str]]:
    issues: list[tuple[Exception_, str]] = []
    for f in rec.all("postcode"):
        if not UK_POSTCODE.match(str(f.value)):
            issues.append((Exception_.FAILED_VALIDATION, f"postcode '{f.value}' is not a valid UK postcode ({f.source.cite()})"))
    locs = rec.all("location")
    declared = rec.get("declared_total_si")
    if locs and declared:
        total = sum(l.value["buildings"] + l.value["contents"] for l in locs)
        if abs(total - declared.value) > CONFLICT_TOLERANCE * max(total, declared.value):
            issues.append((Exception_.CONFLICTING_DATA,
                           f"total sum insured £{declared.value:,} ({declared.source.cite()}) vs schedule total £{total:,} "
                           f"({locs[0].source.origin})"))
    for name in ("legal_name", "company_number", "trade"):
        vals = {str(f.value).strip().lower() for f in rec.all(name)}
        if len(vals) > 1:
            issues.append((Exception_.CONFLICTING_DATA, f"documents disagree on {name}: {sorted(vals)}"))
    return issues


def customer_category(rec: RiskRecord) -> CustomerCategory:
    """FCA SME watershed, simplified: balance sheet is rarely in a submission, and linked or
    partner enterprises are not visible here, so anything not clearly decided is treated as
    in scope of Consumer Duty until a person confirms it."""
    turnover, staff = rec.value("turnover"), rec.value("employees")
    if turnover is None or staff is None:
        return CustomerCategory.UNCERTAIN
    if staff < MICRO_EMPLOYEES and turnover <= MICRO_TURNOVER_GBP:
        return CustomerCategory.MICRO
    if turnover < SMALL_TURNOVER_GBP and staff < SMALL_EMPLOYEES:
        return CustomerCategory.SMALL
    if turnover >= SMALL_TURNOVER_GBP:
        return CustomerCategory.LARGER
    return CustomerCategory.UNCERTAIN  # small turnover but 50+ staff: depends on balance sheet


def consumer_duty_in_scope(cat: CustomerCategory) -> bool:
    return cat is not CustomerCategory.LARGER
