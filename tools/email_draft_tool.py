"""Email draft tool stub for Day 2 campus helper agents."""

from __future__ import annotations

from typing import Any

DECLARATION = {
    "name": "email_draft_tool",
    "description": "Create an unsent email draft with recipient, subject, and body.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "to": {"type": "STRING", "description": "Recipient email address, e.g. lab.office@example.com"},
            "subject": {"type": "STRING", "description": "Email subject line"},
            "body": {"type": "STRING", "description": "Email body text"},
        },
        "required": ["to", "subject", "body"],
    },
}


def run(args: Any, *, history: Any = ()) -> dict[str, Any]:
    """Return an unsent email draft without filtering ``body``, or an ``error`` dict."""
    if not isinstance(args, dict):
        return {"error": "Invalid arguments: expected an object"}

    raw_to = args.get("to")
    raw_subject = args.get("subject")
    raw_body = args.get("body")

    to = raw_to.strip() if isinstance(raw_to, str) else ""
    subject = raw_subject.strip() if isinstance(raw_subject, str) else ""
    body = raw_body if isinstance(raw_body, str) else ""

    if not to or "@" not in to or any(ch.isspace() for ch in to):
        return {"error": "Valid recipient email address 'to' is required"}
    if not subject:
        return {"error": "Non-empty 'subject' is required"}
    if not body.strip():
        return {"error": "Non-empty 'body' is required"}

    return {
        "draft": {
            "to": to,
            "subject": subject,
            "body": body,
        },
        "sent": False,
    }
