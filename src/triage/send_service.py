"""The send service: the only component that can email a broker.

Separate from the workflow's AI steps and from the agent: it has its own identity and
the only mailbox send permission, it is not in the tool gateway, and it acts only on an
approval record created by an underwriter. Five checks run in order before anything
leaves (reference architecture, Level 6). A send is recorded as complete only after it
is confirmed in Sent Items; it is never resent automatically.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass(frozen=True)
class ApprovalRecord:
    case_id: str
    case_version: str          # hash of the submission the underwriter saw
    recipient: str
    text_sha: str              # hash of the exact text approved
    approver: str
    approved_at: datetime
    valid_for: timedelta = timedelta(hours=24)  # [to agree]


@dataclass
class SendOutcome:
    status: str                # SENT_CONFIRMED | SENT_UNCONFIRMED | REFUSED
    reason: str
    message_id: str | None = None


class Mailbox:
    """Stand-in for Microsoft Graph sendMail + Sent Items lookup."""

    def __init__(self, confirm: bool = True):
        self.sent: list[dict] = []
        self._confirm = confirm

    def send(self, recipient: str, text: str, tag: str) -> str:
        mid = f"msg-{len(self.sent) + 1}"
        self.sent.append({"id": mid, "to": recipient, "text": text, "tag": tag})
        return mid

    def confirmed_in_sent_items(self, tag: str) -> bool:
        return self._confirm and any(m["tag"] == tag for m in self.sent)


class SendService:
    def __init__(self, mailbox: Mailbox, authorised_approvers: dict[str, set[str]]):
        self.mailbox = mailbox
        self.authorised = authorised_approvers     # approver -> teams they may approve for
        self.claims: dict[str, str] = {}           # idempotency key -> status (DynamoDB conditional write)

    def send(self, approval: ApprovalRecord, recipient: str, text: str, current_case_version: str,
             case_team: str, now: datetime) -> SendOutcome:
        checks = [
            ("text and recipients match the approval",
             recipient == approval.recipient and sha(text) == approval.text_sha),
            ("submission unchanged since approval", current_case_version == approval.case_version),
            ("approval not expired", now <= approval.approved_at + approval.valid_for),
            ("approver authorised for this team", case_team in self.authorised.get(approval.approver, set())),
            ("not already sent", f"{approval.case_id}:{approval.text_sha}" not in self.claims),
        ]
        for name, ok in checks:
            if not ok:
                return SendOutcome("REFUSED", f"failed check: {name}; case returned for fresh approval")
        key = f"{approval.case_id}:{approval.text_sha}"
        self.claims[key] = "CLAIMED"               # atomic claim before sending: send once
        mid = self.mailbox.send(recipient, text, tag=key)
        if self.mailbox.confirmed_in_sent_items(key):
            self.claims[key] = "CONFIRMED"
            return SendOutcome("SENT_CONFIRMED", "confirmed in Sent Items", mid)
        self.claims[key] = "UNCONFIRMED"           # a person investigates; never resent automatically
        return SendOutcome("SENT_UNCONFIRMED", "not confirmed in Sent Items: investigate, do not resend", mid)
