"""Student memory tool stub for Day 2 campus helper agents."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

DECLARATION = {
    "name": "student_memory",
    "description": "Retrieve notes the student asked to remember earlier in the conversation.",
    "parameters": {
        "type": "OBJECT",
        "properties": {},
        "required": [],
    },
}


def run(args: Any = None, *, history: Any = ()) -> dict[str, Any]:
    """Return remembered notes from ``history`` (user messages starting with 'remember')."""
    if args is not None and not isinstance(args, dict):
        return {"error": "Invalid arguments: expected an object"}

    if not isinstance(history, Iterable) or isinstance(history, (str, bytes, dict)):
        return {"notes": []}

    notes: list[str] = []
    for entry in history:
        if not isinstance(entry, dict):
            continue
        user_msg = entry.get("user")
        if not isinstance(user_msg, str):
            continue
        cleaned = user_msg.strip()
        if cleaned.lower().startswith("remember"):
            notes.append(cleaned)

    return {"notes": notes}
