"""Step 5, Enrich: add facts from approved sources. The only agent candidate.

Two implementations with the same output, so they can be compared (reference
architecture, Level 4 and key decision 2):

* RulesEnricher: a fixed sequence of look-ups.
* AgentEnricher: a bounded plan-act-observe loop. A planner chooses the next look-up;
  every call goes through the gateway; it stops at its step, time and call budget.
  OfflinePlanner stands in for the model (deterministic, so the eval is repeatable). In
  the target design the planner is a Bedrock model running in AgentCore Runtime,
  built with Strands Agents.

The agent is kept only if it beats the rules version on agreed measures in shadow.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .gateway import BudgetBreach, Gateway, PolicyDenied
from .models import Exception_, Fact, Source
from .sources import norm_name


@dataclass
class EnrichResult:
    facts: dict[str, Fact] = field(default_factory=dict)
    exceptions: list[tuple[Exception_, str]] = field(default_factory=list)
    calls: int = 0


def _src(tool: str, query: str) -> Source:
    return Source(tool, query, f"tool:{tool}")


def _accept_company(gw: Gateway, res: EnrichResult, hit: dict, query: str) -> None:
    if norm_name(hit["name"]) != norm_name(gw.ctx.legal_name):
        res.exceptions.append((Exception_.ENTITY_MISMATCH,
                               f"company {hit['company_number']} is '{hit['name']}', not '{gw.ctx.legal_name}'"))
        return
    if hit["status"] != "active":
        res.exceptions.append((Exception_.ENTITY_MISMATCH, f"company {hit['company_number']} status is {hit['status']}"))
        return
    gw.ctx.verified_company_number = hit["company_number"]
    res.facts["company_number"] = Fact(hit["company_number"], _src("company_lookup", query))
    res.facts["company_status"] = Fact(hit["status"], _src("company_lookup", query))


def _perils_policies_claims(gw: Gateway, res: EnrichResult) -> None:
    for pc in sorted(gw.ctx.postcodes):
        r = gw.call("peril_by_postcode", postcode=pc)
        res.facts[f"flood_score:{pc}"] = Fact(r["flood_score"], _src("peril_by_postcode", pc))
    if gw.ctx.verified_company_number:
        pols = gw.call("policy_search", company_number=gw.ctx.verified_company_number)
        gw.ctx.known_policy_ids = {p["policy_id"] for p in pols}
        res.facts["existing_policies"] = Fact([p["policy_id"] for p in pols], _src("policy_search", gw.ctx.verified_company_number))
        count = 0
        for p in pols:
            c = gw.call("claims_summary", policy_id=p["policy_id"])
            count += c["count_5y"]
        if pols:
            res.facts["internal_claims_5y"] = Fact(count, _src("claims_summary", ",".join(sorted(gw.ctx.known_policy_ids))))


class RulesEnricher:
    name = "rules"

    def run(self, gw: Gateway, sole_trader: bool) -> EnrichResult:
        res = EnrichResult()
        try:
            if not sole_trader:
                query = f"number={gw.ctx.company_number}" if gw.ctx.company_number else f"name={gw.ctx.legal_name}"
                hits = gw.call("company_lookup", **({"number": gw.ctx.company_number} if gw.ctx.company_number
                                                     else {"name": gw.ctx.legal_name}))
                if len(hits) != 1:
                    res.exceptions.append((Exception_.ENTITY_MISMATCH, f"{len(hits)} Companies House matches for {query}"))
                else:
                    _accept_company(gw, res, hits[0], query)
            if not res.exceptions:
                _perils_policies_claims(gw, res)
        except BudgetBreach as e:
            res.exceptions.append((Exception_.BUDGET_BREACH, str(e)))
        except PolicyDenied as e:
            res.exceptions.append((Exception_.ENTITY_MISMATCH, str(e)))
        res.calls = len(gw.decisions)
        return res


class OfflinePlanner:
    """Chooses the next look-up from what is known so far. Stand-in for the model's choice."""

    def next_action(self, gw: Gateway, state: dict) -> tuple[str, dict] | None:
        if state["need_company"] and not state["company_done"]:
            tried = state["company_queries"]
            options = []
            if gw.ctx.company_number:
                options.append({"number": gw.ctx.company_number})
            options.append({"name": gw.ctx.legal_name})
            for pc in sorted(gw.ctx.postcodes):  # several namesakes? narrow by the risk postcode
                options.append({"name": gw.ctx.legal_name, "postcode": pc})
            for opt in options:
                if opt not in tried:
                    return "company_lookup", opt
            return None
        return None


class AgentEnricher:
    name = "agent"

    def __init__(self, planner=None):
        self.planner = planner or OfflinePlanner()

    def run(self, gw: Gateway, sole_trader: bool) -> EnrichResult:
        res = EnrichResult()
        state = {"need_company": not sole_trader, "company_done": False, "company_queries": []}
        try:
            while True:  # plan -> act (via gateway) -> observe; bounded by the gateway's limits
                action = self.planner.next_action(gw, state)
                if action is None:
                    break
                tool, args = action
                state["company_queries"].append(args)
                hits = gw.call(tool, **args)
                if len(hits) == 1:
                    state["company_done"] = True
                    _accept_company(gw, res, hits[0], ",".join(f"{k}={v}" for k, v in args.items()))
                elif hits and "number" in args:  # a number should be unique; anything else is a mismatch
                    state["company_done"] = True
                    res.exceptions.append((Exception_.ENTITY_MISMATCH, f"{len(hits)} matches for company number"))
            if state["need_company"] and not state["company_done"]:
                res.exceptions.append((Exception_.ENTITY_MISMATCH, "could not identify a single matching company"))
            if not res.exceptions:
                _perils_policies_claims(gw, res)
        except BudgetBreach as e:
            res.exceptions.append((Exception_.BUDGET_BREACH, str(e)))
        except PolicyDenied as e:
            res.exceptions.append((Exception_.ENTITY_MISMATCH, str(e)))
        res.calls = len(gw.decisions)
        return res
