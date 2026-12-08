"""The workflow spine. Stand-in for AWS Step Functions.

The workflow, not a model, owns the order of steps, the state, the exception route
and the audit trail. Steps and how each is built (reference architecture, Level 4):

    1 Ingest      deterministic   store originals unchanged, open the case
    2 Extract     model call      documents -> risk record with provenance
    3 Validate    deterministic   required fields, conflicts, customer category
    4 Screen      deterministic   existing sanctions service result (never overridden)
    5 Enrich      agent candidate look-ups through the gateway, bounded
    6 Assess      fixed pipeline  rules -> retrieve -> one model call -> verify citations
    7 Draft       model call      triage pack and missing-information request
    8 Review      human           underwriter accepts, edits or rejects
    9 Act         send service    approval-bound, five checks, send once
   10 Learn       offline         adjudicated labels feed the evaluation sets

Steps 8-10 happen after this function returns (see send_service.py and eval/).
Before any AI step, every document is screened; a suspected hidden instruction skips
all AI steps for that case and sends it to a person.
"""
from __future__ import annotations

import hashlib

from . import validate
from .assess import OfflineTradeEvaluator, assess
from .audit import AuditLog
from .draft import missing_info_request, triage_pack
from .enrich import RulesEnricher
from .extract import OfflineExtractor, build_record
from .gateway import CaseContext, Gateway
from .guardrails import redact, remove_special_category, screen_for_injection
from .guidelines import Guidelines
from .models import CaseResult, CaseState, Exception_, RiskRecord, Submission
from .sources import Sources


class Workflow:
    def __init__(self, extractor=None, enricher=None, sources: Sources | None = None,
                 guidelines: Guidelines | None = None, evaluator=None, audit: AuditLog | None = None):
        self.extractor = extractor or OfflineExtractor()
        self.enricher = enricher or RulesEnricher()
        self.sources = sources or Sources()
        self.guidelines = guidelines or Guidelines()
        self.evaluator = evaluator or OfflineTradeEvaluator(self.guidelines)
        self.audit = audit or AuditLog()
        self.kill_switch = False  # one control returns all work to the manual process

    def run(self, sub: Submission) -> CaseResult:
        cid = sub.submission_id
        sub_hash = hashlib.sha256("".join(d.name + d.text for d in sub.documents).encode()).hexdigest()
        trace: list[dict] = []
        flags: list[str] = []

        def step(n, name, kind, **kw):
            trace.append({"step": n, "name": name, "kind": kind, **kw})
            self.audit.write(cid, name, kind=kind, **kw)

        def manual(exc, rec=None, enrich=None, cat=None):
            step(0, "exception_route", "deterministic", reasons=[e.value for e, _ in exc])
            return CaseResult(cid, sub_hash, CaseState.MANUAL_QUEUE, exc, rec or RiskRecord(), enrich or {}, None, cat,
                              None, None, [], flags, trace)

        # 1 Ingest: originals are stored before anything else, so nothing received is lost.
        step(1, "ingest", "deterministic", submission_sha256=sub_hash, documents=len(sub.documents))
        if self.kill_switch:
            return manual([(Exception_.KILL_SWITCH, "kill switch on: manual process")])

        # Pre-AI screening: special category data out, contact details out, hidden instructions checked.
        clean_docs, findings, redactions = [], [], {}
        for d in sub.documents:
            text, n_special = remove_special_category(d.text)
            if n_special and "SPECIAL_CATEGORY_DATA_EXCLUDED" not in flags:
                flags.append("SPECIAL_CATEGORY_DATA_EXCLUDED")
            text, counts = redact(text)
            for k, v in counts.items():
                redactions[k] = redactions.get(k, 0) + v
            findings += screen_for_injection(d.name, text)
            clean_docs.append((d.name, text))
        step(1, "screen_inputs", "deterministic", redactions=redactions, safety_findings=len(findings), flags=list(flags))
        if findings:
            return manual([(Exception_.SAFETY_FILTER, f"{f.source}: '...{f.excerpt.strip()}...'") for f in findings])

        # 2 Extract (model call)
        rec = build_record(clean_docs, self.extractor)
        step(2, "extract", "model", extractor=self.extractor.name, fields=sorted(rec.facts))

        # 3 Validate
        issues = validate.check(rec)
        missing = validate.missing_fields(rec)
        category = validate.customer_category(rec)
        step(3, "validate", "deterministic", issues=[i.value for i, _ in issues], missing=missing, category=category.value)
        if issues:
            return manual(issues, rec, cat=category)

        enrich: dict = {}
        assessment = None
        if rec.get("legal_name"):
            # 4 Screen: the existing sanctions service decides; this system never overrides it.
            result = self.sources.sanctions_result(rec.value("legal_name"))
            step(4, "screen", "deterministic", sanctions=result)
            if result != "clear":
                return manual([(Exception_.SANCTIONS_REFERRAL, "existing sanctions screening returned a potential match")],
                              rec, cat=category)

            # 5 Enrich (agent candidate), every call through the gateway.
            postcodes = {f.value["postcode"] for f in rec.all("location")} | {str(f.value) for f in rec.all("postcode")}
            ctx = CaseContext(cid, rec.value("legal_name"), rec.value("company_number"), postcodes)
            gw = Gateway(self.sources, ctx, guidelines=self.guidelines)
            sole_trader = "sole trader" in str(rec.value("legal_form", "")).lower()
            er = self.enricher.run(gw, sole_trader)
            enrich = er.facts
            step(5, "enrich", "agent" if self.enricher.name == "agent" else "deterministic",
                 enricher=self.enricher.name, tool_calls=gw.decisions)
            if er.exceptions:
                return manual(er.exceptions, rec, enrich, category)
            if "internal_claims_5y" in enrich and enrich["internal_claims_5y"].value != rec.value("claims_count_5y"):
                flags.append("CLAIMS_HISTORY_DIFFERS_FROM_OUR_RECORDS")

            # 6 Assess (fixed pipeline) -- only when the minimum information is present.
            if not missing:
                assessment, exc = assess(rec, enrich, self.guidelines, self.evaluator)
                step(6, "assess", "model", outcome=assessment.outcome.value if assessment else None,
                     referrals=[c.section_id for c in assessment.referrals] if assessment else [],
                     guideline_version=self.guidelines.version)
                if exc:
                    return manual(exc, rec, enrich, category)

        # 7 Draft
        pack = triage_pack(cid, rec, enrich, assessment, category, missing, flags)
        draft = missing_info_request(rec.value("legal_name"), missing) if missing else None
        state = CaseState.AWAITING_APPROVAL if draft else CaseState.PACK_READY
        step(7, "draft", "model", state=state.value, draft_request=bool(draft))
        return CaseResult(cid, sub_hash, state, [], rec, enrich, assessment, category, pack, draft, missing, flags, trace)
