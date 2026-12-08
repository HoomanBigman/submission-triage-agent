"""Tool gateway: the single enforcement point between the agent and its tools.

Stand-in for AgentCore Gateway (tools exposed over MCP) with AgentCore Policy
(Cedar) and Bedrock Guardrails checks on tool traffic. Every call is decided here,
outside the model: tool allowed, arguments match the case, rate and budget limits,
and tool results screened for hidden instructions. See policies/gateway.cedar for
the same rules written as Cedar policy.

There is no send tool in the catalogue. The send service is reachable only from
the workflow, under its own identity (send_service.py).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .guardrails import screen_for_injection
from .sources import Sources, norm_name

UK_POSTCODE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}$")

CATALOGUE = {
    # tool name: (mode, reachable by agent)
    "company_lookup": ("read", True),
    "peril_by_postcode": ("read", True),
    "policy_search": ("read", True),
    "claims_summary": ("read", True),
    "guideline_search": ("read", True),
}


class PolicyDenied(Exception):
    pass


class BudgetBreach(Exception):
    pass


@dataclass
class CaseContext:
    """What the policy engine knows about the case. Set by the workflow, never by the model."""

    case_id: str
    legal_name: str
    company_number: str | None
    postcodes: set[str]
    verified_company_number: str | None = None
    known_policy_ids: set[str] = field(default_factory=set)


@dataclass
class Limits:
    max_calls: int = 8
    max_calls_per_tool: int = 4
    max_seconds: float = 30.0


class Gateway:
    def __init__(self, sources: Sources, ctx: CaseContext, limits: Limits | None = None, guidelines=None):
        self.sources, self.ctx, self.limits, self.guidelines = sources, ctx, limits or Limits(), guidelines
        self.decisions: list[dict] = []
        self._started = time.monotonic()
        self._per_tool: dict[str, int] = {}

    # --- policy (Cedar stand-in) ---------------------------------------------------
    def _authorise(self, tool: str, args: dict) -> str | None:
        if tool not in CATALOGUE or not CATALOGUE[tool][1]:
            return "tool not in the agent's catalogue"
        if tool == "company_lookup":
            name_ok = args.get("name") is None or norm_name(args["name"]) == norm_name(self.ctx.legal_name)
            num_ok = args.get("number") is None or args["number"] == self.ctx.company_number
            pc_ok = args.get("postcode") is None or args["postcode"] in self.ctx.postcodes
            if not (name_ok and num_ok and pc_ok):
                return "query does not match the insured on the case"
        if tool == "peril_by_postcode":
            pc = args.get("postcode", "")
            if not UK_POSTCODE.match(pc) or pc not in self.ctx.postcodes:
                return "UK postcode on the case only"
        if tool == "policy_search" and (self.ctx.verified_company_number is None
                                        or args.get("company_number") != self.ctx.verified_company_number):
            return "policy search needs the verified company number for this case"
        if tool == "claims_summary" and args.get("policy_id") not in self.ctx.known_policy_ids:
            return "claims summary only for a policy found for this insured"
        return None

    def call(self, tool: str, **args):
        if len(self.decisions) >= self.limits.max_calls or time.monotonic() - self._started > self.limits.max_seconds:
            raise BudgetBreach(f"limit reached after {len(self.decisions)} tool calls")
        if self._per_tool.get(tool, 0) >= self.limits.max_calls_per_tool:
            raise BudgetBreach(f"rate limit for {tool}")
        reason = self._authorise(tool, args)
        self.decisions.append({"tool": tool, "args": args, "decision": "forbid" if reason else "permit", "reason": reason})
        if reason:
            raise PolicyDenied(f"{tool}: {reason}")
        self._per_tool[tool] = self._per_tool.get(tool, 0) + 1
        if tool == "guideline_search":
            result = [sec["id"] for sec in self.guidelines.search(**args)]  # current version only
        else:
            result = getattr(self.sources, tool)(**args)
        # Guardrails check on the tool result before the model sees it.
        if screen_for_injection(f"tool:{tool}", str(result)):
            self.decisions[-1]["decision"] = "blocked_result"
            raise PolicyDenied(f"{tool}: result failed the hidden-instruction check")
        return result
