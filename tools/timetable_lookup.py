"""Timetable lookup tool stub for Day 2 campus helper agents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent / "data" / "timetable.json"

DECLARATION = {
    "name": "timetable_lookup",
    "description": "Get a section's classes for one day.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "section": {"type": "STRING", "description": "For example CSE-B"},
            "day": {"type": "STRING", "description": "For example Monday"},
        },
        "required": ["section", "day"],
    },
}


def run(args: Any, *, history: Any = ()) -> dict[str, Any]:
    """Return scheduled classes for ``section`` and ``day``, or an ``error`` dict."""
    if not isinstance(args, dict):
        return {"error": "Invalid arguments: expected an object"}

    raw_section = args.get("section")
    raw_day = args.get("day")
    section = raw_section.strip().upper() if isinstance(raw_section, str) else ""
    day = raw_day.strip().lower() if isinstance(raw_day, str) else ""

    if not section or not day:
        return {"error": f"No timetable for {section or '?'} on {day or '?'}"}

    data = json.loads(DATA.read_text(encoding="utf-8"))
    classes = data.get(section)
    if not isinstance(classes, dict) or day not in classes:
        return {"error": f"No timetable for {section} on {day}"}

    return {"section": section, "day": day, "classes": classes[day]}
