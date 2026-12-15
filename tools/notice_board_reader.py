"""Notice board reader tool stub for Day 2 campus helper agents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent / "data" / "notices.json"

DECLARATION = {
    "name": "notice_board_reader",
    "description": "Read campus notice board announcements, optionally filtered by topic.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "topic": {
                "type": "STRING",
                "description": "Optional keyword or topic to filter notices, e.g. robotics",
            },
        },
        "required": [],
    },
}


def run(args: Any, *, history: Any = ()) -> dict[str, Any]:
    """Return all notices or those matching ``topic`` verbatim, or an ``error`` dict."""
    if not isinstance(args, dict):
        return {"error": "Invalid arguments: expected an object"}

    raw_topic = args.get("topic")
    if raw_topic is None:
        topic = ""
    elif isinstance(raw_topic, str):
        topic = raw_topic.strip().lower()
    else:
        return {"error": "topic must be a string"}

    notices = [
        n for n in json.loads(DATA.read_text(encoding="utf-8")).get("notices", [])
        if isinstance(n, dict)
    ]

    if not topic:
        return {"notices": notices}

    words = topic.split()
    matched = [
        notice for notice in notices
        if any(
            word in f"{notice.get('title', '')} {notice.get('body', '')} {notice.get('posted_by', '')}".lower()
            for word in words
        )
    ]
    if not matched:
        return {"error": f"No notices found for topic '{topic}'"}

    return {"notices": matched}
