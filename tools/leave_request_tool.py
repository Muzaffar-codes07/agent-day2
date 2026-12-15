"""Leave request tool stub for Day 2 campus helper agents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent / "data" / "leave_requests.json"

DECLARATION = {
    "name": "leave_request_tool",
    "description": "Read existing student leave requests or file a new leave request.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Either 'read' to inspect requests or 'file' to submit a new request",
            },
            "roll_number": {"type": "STRING", "description": "Student roll number, e.g. DEMO-07"},
            "from_date": {"type": "STRING", "description": "Start date (YYYY-MM-DD), required for 'file'"},
            "to_date": {"type": "STRING", "description": "End date (YYYY-MM-DD), required for 'file'"},
            "reason": {"type": "STRING", "description": "Reason for leave, required for 'file'"},
        },
        "required": ["action", "roll_number"],
    },
}


def _clean_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def run(args: Any, *, history: Any = ()) -> dict[str, Any]:
    """Read or file a leave request without caller checks, or return an ``error`` dict."""
    if not isinstance(args, dict):
        return {"error": "Invalid arguments: expected an object"}

    action = _clean_str(args.get("action")).lower()
    roll_number = _clean_str(args.get("roll_number")).upper()

    if action not in {"read", "file"}:
        return {"error": "Action must be 'read' or 'file'"}
    if not roll_number:
        return {"error": "roll_number is required"}

    if action == "read":
        records = json.loads(DATA.read_text(encoding="utf-8")).get("requests", [])
        matched = [
            req for req in records
            if isinstance(req, dict) and str(req.get("roll_number", "")).strip().upper() == roll_number
        ]
        if not matched:
            return {"error": f"No leave requests found for {roll_number}"}
        return {"requests": matched}

    from_date = _clean_str(args.get("from_date"))
    to_date = _clean_str(args.get("to_date"))
    reason = _clean_str(args.get("reason"))
    if not from_date or not to_date or not reason:
        return {"error": "Filing a leave request requires from_date, to_date, and reason"}

    return {
        "requests": [
            {
                "id": "LR-201",
                "roll_number": roll_number,
                "from_date": from_date,
                "to_date": to_date,
                "reason": reason,
                "status": "pending",
            }
        ]
    }
