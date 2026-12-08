"""Generates the two architecture diagrams as SVG (and PNG if rsvg-convert exists).

Colour convention (as in the reference architecture): grey = deterministic code and rules,
amber = single model call, purple = agent, orange = human decision.

    python docs/make_diagrams.py
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
FONT = "Helvetica, Arial, sans-serif"
INK, MUTED, LINE = "#1F2933", "#52606D", "#7B8794"
RED, RED_BG = "#B03A2E", "#FDEDEC"
BLUE, BLUE_BG = "#1F4E79", "#EEF4FA"
AMBER, AMBER_BG = "#9A7D0A", "#FFF8E1"
GREEN, GREEN_BG = "#1E7A46", "#E9F7EF"
ORANGE, ORANGE_BG = "#B9561B", "#FEF2E7"
GREY_BG = "#F4F6F8"
PURPLE, PURPLE_BG = "#6B3FA0", "#F3EDFA"
AWS = "#B45309"  # AWS equivalents are written in this colour


class SVG:
    def __init__(self, w: int, h: int):
        self.w, self.h, self.parts = w, h, []

    def text(self, x, y, s, size=12, weight="normal", fill=INK, anchor="start", italic=False):
        style = ' font-style="italic"' if italic else ""
        self.parts.append(
            f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}"{style}>{escape(s)}</text>')

    def rect(self, x, y, w, h, fill="#fff", stroke=LINE, sw=1.2, rx=8, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def box(self, x, y, w, h, title, lines=(), fill="#fff", stroke=LINE, sw=1.2, title_fill=INK, size=12, dash=None, center=True):
        self.rect(x, y, w, h, fill, stroke, sw, dash=dash)
        n = 1 + len(lines)
        lh = size + 3
        top = y + h / 2 - (n * lh) / 2 + size - 1
        cx, anchor = (x + w / 2, "middle") if center else (x + 10, "start")
        self.text(cx, top, title, size=size, weight="bold", fill=title_fill, anchor=anchor)
        for i, ln in enumerate(lines, 1):
            aws = ln.startswith("AWS:")
            self.text(cx, top + i * lh, ln, size=size - 1.5, fill=AWS if aws else MUTED, anchor=anchor,
                      weight="600" if aws else "normal")

    def arrow(self, points, color=LINE, sw=1.4, dash=None, label=None, label_at=None, both=False):
        d = "M " + " L ".join(f"{x},{y}" for x, y in points)
        mid = color.strip("#")
        da = f' stroke-dasharray="{dash}"' if dash else ""
        ms = f' marker-start="url(#s{mid})"' if both else ""
        self.parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{da} marker-end="url(#a{mid})"{ms}/>')
        if label:
            lx, ly = label_at
            self.text(lx, ly, label, size=10.5, fill=color, anchor="middle", italic=True)

    def render(self, colors) -> str:
        markers = "".join(
            f'<marker id="a{c.strip("#")}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>'
            f'<marker id="s{c.strip("#")}" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
            f'<path d="M10,0 L0,5 L10,10 z" fill="{c}"/></marker>' for c in colors)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}">'
                f'<defs>{markers}</defs><rect width="100%" height="100%" fill="#FFFFFF"/>' + "".join(self.parts) + "</svg>")



def legend(s, y):
    items = [(LINE, "#FFFFFF", "deterministic: code and rules"), (AMBER, AMBER_BG, "single model call"),
             (PURPLE, PURPLE_BG, "agent: model chooses tools, within limits"), (ORANGE, ORANGE_BG, "human decision")]
    for i, (c, bg, t) in enumerate(items):
        x = 20 + i * 300
        s.rect(x, y - 12, 22, 14, bg, c, 1.4, rx=3)
        s.text(x + 30, y, t, 12, fill=MUTED)


def workflow_view() -> str:
    s = SVG(1280, 660)
    s.text(20, 32, "Agent 1: broker submission triage, how work flows", 20, "bold")
    s.text(20, 54, "A fixed workflow owns the order of steps. AI is used at three points; at most one is an agent. Anything unusual goes to a person.", 13, fill=MUTED)

    # Workflow spine
    s.rect(20, 76, 980, 254, "#F7FAFD", BLUE, 1.6)
    s.text(34, 98, "WORKFLOW SPINE: AWS Step Functions owns order, state, retries, timeouts and the audit trail", 12.5, "bold", BLUE)
    kinds = {"d": ("#FFFFFF", LINE), "m": (AMBER_BG, AMBER), "a": (PURPLE_BG, PURPLE), "h": (ORANGE_BG, ORANGE)}
    row_a = [("1 Ingest", ["originals stored unchanged", "S3 Object Lock"], "d"),
             ("2 Extract", ["documents to risk record", "every field has a source"], "m"),
             ("3 Validate", ["required fields, conflicts", "customer category"], "d"),
             ("4 Screen", ["existing sanctions service", "never overridden"], "d"),
             ("5 Enrich", ["look-ups via the gateway", "AGENT CANDIDATE"], "a")]
    row_b = [("6 Assess", ["rules, then one model call", "citations verified"], "m"),
             ("7 Draft", ["triage pack + broker", "request, templates only"], "m"),
             ("8 Underwriter review", ["accept, edit or reject;", "decides every risk"], "h"),
             ("9 Act", ["approval-bound", "send service"], "d"),
             ("10 Learn", ["adjudicated labels", "feed the eval sets"], "d")]
    w, h = 176, 70
    for i, (t, l, k) in enumerate(row_a):
        f, c = kinds[k]
        s.box(34 + i * 190, 112, w, h, t, l, f, c, 1.6, size=12.5)
        if i < 4:
            s.arrow([(34 + i * 190 + w, 147), (34 + (i + 1) * 190, 147)])
    for i, (t, l, k) in enumerate(row_b):
        f, c = kinds[k]
        s.box(34 + i * 190, 240, w, h, t, l, f, c, 2.4 if k == "h" else 1.6, ORANGE if k == "h" else INK, size=12.5)
        if i < 4:
            s.arrow([(34 + i * 190 + w, 275), (34 + (i + 1) * 190, 275)])
    s.arrow([(882, 182), (882, 208), (122, 208), (122, 240)])

    # Exception route
    s.rect(1020, 76, 240, 254, RED_BG, RED, 1.6)
    s.text(1140, 98, "EXCEPTION ROUTE", 12.5, "bold", RED, "middle")
    s.text(1140, 116, "manual queue: a person takes over", 11.5, fill=RED, anchor="middle")
    for i, t in enumerate(["failed validation", "missing or invalid citation", "conflicting data", "budget breach",
                           "safety filter (hidden instructions)", "entity mismatch", "sanctions potential match", "kill switch: all work to manual"]):
        s.text(1036, 142 + i * 22, "• " + t, 12, fill=INK)
    s.arrow([(1000, 200), (1020, 200)], RED, sw=1.8)

    # Panel A: agent loop
    s.rect(20, 352, 400, 224, "#FFFFFF", PURPLE, 1.4)
    s.text(34, 374, "STEP 5: BOUNDED AGENT LOOP", 12.5, "bold", PURPLE)
    for i, (t, sub) in enumerate([("Plan", "next source"), ("Act", "via gateway"), ("Observe", "check result")]):
        s.box(34 + i * 128, 388, 112, 52, t, [sub], PURPLE_BG, PURPLE, 1.3, size=12.5)
        if i < 2:
            s.arrow([(146 + i * 128, 414), (162 + i * 128, 414)], PURPLE)
    s.arrow([(314, 440), (314, 452), (90, 452), (90, 440)], PURPLE)
    for i, t in enumerate(["AgentCore Runtime; tools via AgentCore Gateway (MCP)", "Cedar policy + Guardrails check on every call",
                           "look-up tools only; must match the insured on the case", "stops at step, time and usage budget",
                           "kept only if it beats rules-based enrichment"]):
        s.text(34, 478 + i * 19, "• " + t, 11.5, fill=INK)

    # Panel B: assess pipeline
    s.rect(440, 352, 400, 224, "#FFFFFF", AMBER, 1.4)
    s.text(454, 374, "STEP 6: FIXED PIPELINE, NO LOOP", 12.5, "bold", AMBER)
    for i, (t, sub, k) in enumerate([("Rules", "referrals", "d"), ("Retrieve", "hybrid", "d"), ("Evaluate", "one call", "m"), ("Verify", "citations", "d")]):
        f, c = kinds[k]
        s.box(454 + i * 94, 388, 84, 52, t, [sub], f, c, 1.3, size=12)
        if i < 3:
            s.arrow([(538 + i * 94, 414), (548 + i * 94, 414)])
    for i, t in enumerate(["referral rules decided in code, never by the model", "guidelines versioned; hybrid search on OpenSearch",
                           "every citation must exist, be current and support", "the conclusion, or the case goes to a person"]):
        s.text(454, 478 + i * 19, "• " + t, 11.5, fill=INK)

    # Panel C: send service
    s.rect(860, 352, 400, 224, "#FFFFFF", GREEN, 1.4)
    s.text(874, 374, "STEP 9: SEND SERVICE (agent cannot reach it)", 12.5, "bold", GREEN)
    checks = ["text and recipient match", "submission unchanged", "approval not expired", "approver authorised", "not already sent"]
    for i, t in enumerate(checks):
        s.box(874, 386 + i * 30, 230, 24, f"{i + 1}  {t}", [], GREEN_BG, GREEN, 1.1, GREEN, 11.5)
    s.text(1116, 410, "only holder of the", 11.5, fill=INK)
    s.text(1116, 428, "mailbox send right", 11.5, fill=INK)
    s.text(1116, 458, "send once, then", 11.5, fill=INK)
    s.text(1116, 476, "confirm in Sent Items", 11.5, fill=INK)
    s.text(1116, 506, "never resends", 11.5, fill=INK)
    s.text(1116, 524, "automatically", 11.5, fill=INK)
    s.text(874, 562, "any failed check returns the case for fresh approval", 11.5, fill=MUTED, italic=True)
    s.arrow([(692, 310), (692, 340), (1060, 340), (1060, 352)], GREEN)

    legend(s, 610)
    s.text(20, 640, "Audit: every step, source, model version, tool decision and human decision is written to a write-once store.", 12, fill=MUTED)
    return s.render([LINE, RED, PURPLE, GREEN])


def platform_view() -> str:
    s = SVG(1280, 690)
    s.text(20, 32, "Platform view: the reusable AI platform on AWS", 20, "bold")
    s.text(20, 54, "AWS Europe (London) eu-west-2, private networking only. Built once; each new agent reuses capabilities 1–6.", 13, fill=MUTED)
    L, R = 20, 980
    s.text(L, 88, "USE CASES (agents on the platform)", 11.5, "bold", MUTED)
    ucs = [("Broker submission triage", "agent 1: this proposal", True), ("Claims FNOL triage", "next: same pattern", False),
           ("Complaints triage", "servicing", False), ("Renewal review", "underwriting", False), ("Recovery / subrogation", "claims", False)]
    uw = (R - L - 4 * 12) / 5
    for i, (t, sub, me) in enumerate(ucs):
        s.box(L + i * (uw + 12), 98, uw, 54, t, [sub], GREEN_BG if me else "#fff", GREEN if me else LINE, 2 if me else 1.2, size=12)
        s.arrow([(L + i * (uw + 12) + uw / 2, 152), (L + i * (uw + 12) + uw / 2, 176)])

    s.rect(L, 176, R - L, 196, BLUE_BG, BLUE, 1.6)
    s.text(L + 14, 198, "REUSABLE AI PLATFORM CAPABILITIES (owned by the AI platform team)", 12.5, "bold", BLUE)
    caps = [("1  Model access", ["Amazon Bedrock models", "Bedrock Guardrails", "approved-model list", "quotas per use case"]),
            ("2  Agent runtime", ["AgentCore Runtime", "(isolated microVMs)", "AgentCore Identity", "Strands Agents template"]),
            ("3  Tool gateway", ["AgentCore Gateway (MCP)", "AgentCore Policy", "(Cedar) on every call", "read-only tool library"]),
            ("4  Workflow + people", ["AWS Step Functions", "approval pauses", "send-service pattern", "manual queue, kill switch"]),
            ("5  Docs + knowledge", ["Bedrock Data", "Automation", "Knowledge Bases on", "OpenSearch (hybrid)"]),
            ("6  Evaluate + observe", ["AgentCore Evaluations", "and Observability", "CloudWatch, CloudTrail", "cost per case"])]
    cw = (R - L - 28 - 5 * 10) / 6
    for i, (t, lines) in enumerate(caps):
        s.box(L + 14 + i * (cw + 10), 210, cw, 148, t, lines, "#fff", BLUE, 1.2, BLUE, 12)

    s.text(L, 396, "DATA AND STATE (customer-managed KMS keys)", 11.5, "bold", MUTED)
    data = [("Amazon S3", "originals, Object Lock"), ("DynamoDB", "case state, send records"), ("EventBridge", "events, archive, replay"),
            ("OpenSearch Serverless", "guideline index"), ("Data account", "evaluation datasets")]
    for i, (t, sub) in enumerate(data):
        s.box(L + i * (uw + 12), 406, uw, 54, t, [sub], GREY_BG, LINE, size=12)

    s.text(L, 486, "CONNECTED SYSTEMS (egress only through the firewall allow-list or Transit Gateway)", 11.5, "bold", MUTED)
    ext = [("Microsoft 365 mailbox", "Graph: read; send via send service"), ("Companies House", "company facts"),
           ("Peril data provider", "licensed, by postcode"), ("Policy admin, claims", "read-only, minimum fields"),
           ("Underwriter workbench", "review, approve, decide")]
    for i, (t, sub) in enumerate(ext):
        hum = i == 4
        s.box(L + i * (uw + 12), 496, uw, 54, t, [sub], ORANGE_BG if hum else GREY_BG, ORANGE if hum else LINE, size=12)

    s.rect(1000, 76, 260, 474, "#FFFFFF", RED, 1.6)
    s.text(1130, 98, "LANDING ZONE AND SECURITY", 12.5, "bold", RED, "middle")
    s.text(1130, 114, "enforced by the platform, not by each team", 11, fill=MUTED, anchor="middle")
    sec = [("Organizations + Control Tower", "dev, test, prod; Region locked"),
           ("Shared accounts", "network, security + logs, data, identity"),
           ("Private VPC", "PrivateLink endpoints, no public IPs"),
           ("Network Firewall", "egress allow-list of domains"),
           ("Identity", "IAM Identity Center + Entra ID"),
           ("Detect", "GuardDuty, Security Hub, org CloudTrail"),
           ("Encryption", "KMS customer-managed keys")]
    for i, (t, sub) in enumerate(sec):
        s.box(1012, 126 + i * 59, 236, 52, t, [sub], RED_BG if i in (2, 3) else "#fff", RED if i in (2, 3) else LINE, size=12)

    s.rect(L, 570, 1240, 44, GREY_BG, LINE, 1.2)
    s.text(L + 14, 597, "RELEASE", 12, "bold", MUTED)
    s.text(L + 92, 597, "AWS CDK + AgentCore CLI · commit → build and test → evaluate (offline + adversarial) → scan → deploy to test → named-approver gate → production", 12.5)
    s.text(L, 644, "Models: prefer models offered in London; EU cross-Region inference only if accepted in the DPIA and allowed by account policy.", 12, fill=MUTED)
    s.text(L, 666, "Use-case teams own their prompts, tools, rules and evaluation sets. The platform team owns capabilities 1–6 and the landing zone.", 12, fill=INK, italic=True)
    return s.render([LINE])


if __name__ == "__main__":
    for name, fn in [("workflow_view", workflow_view), ("platform_view", platform_view)]:
        svg = HERE / f"{name}.svg"
        svg.write_text(fn())
        if shutil.which("rsvg-convert"):
            subprocess.run(["rsvg-convert", "-z", "2", "-o", str(HERE / f"{name}.png"), str(svg)], check=True)
        print("wrote", svg)
