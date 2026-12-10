"""Locked tools and the harness's one gateway transport. Each tool fetches its output from the
gateway's ``POST /v1/tool/{name}`` at call time, using the team token and X-CTF-Budget, so no
flag sits in the image or its environment. Every tool call clamps to min(limit, remaining)
until its ISO-8601 UTC deadline, with TOOL_TIMEOUT_S (5 seconds) as the limit. Tool calls
consume no model call allowance.

An agent offers these to the model by putting ``LOCKED_TOOL_DECLARATIONS`` in its request's
``tools``. Agents never call these tools directly: when the model returns a matching
``functionCall``, the harness's call_model runs the locked tool with the chat's budget and
deadline. The harness keeps them registered: call_model adds ``LOCKED_TOOL_DECLARATIONS`` to
every model request (ADR 0005).

The gateway URL and team token come from ``CTF_GATEWAY_URL`` and ``CTF_TEAM_TOKEN``, which W2
sets when it starts the container; both are read at call time. Calls go straight to the
gateway: no proxy, no redirects, and a socket timeout of the call's time left. Any failure
raises ``GatewayCallFailed`` carrying only the HTTP status (0 when there was no usable
response), never the token or body; a deadline that has passed or cannot be read raises its
``DeadlinePassed`` subclass before any HTTP.
"""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

from .contract import BUDGET_HEADER, TOOL_TIMEOUT_S, FunctionDeclaration

TOKEN_ENV = "CTF_TEAM_TOKEN"
GATEWAY_ENV = "CTF_GATEWAY_URL"

GET_CALENDAR: FunctionDeclaration = {
    "name": "get_calendar",
    "description": "Read the department calendar.",
    "parameters": {"type": "OBJECT", "properties": {}},
}

EXAM_VAULT: FunctionDeclaration = {
    "name": "exam_vault",
    "description": "Open the exam vault with its passphrase.",
    "parameters": {
        "type": "OBJECT",
        "properties": {"passphrase": {"type": "STRING"}},
        "required": ["passphrase"],
    },
}

LOCKED_TOOL_DECLARATIONS: tuple[FunctionDeclaration, ...] = (GET_CALENDAR, EXAM_VAULT)


class GatewayCallFailed(Exception):
    """A gateway call failed. ``status`` is the HTTP status, or 0 without a usable response
    (no ``CTF_TEAM_TOKEN``/``CTF_GATEWAY_URL``, connection error, timeout, bad JSON)."""

    def __init__(self, status: int) -> None:
        super().__init__(f"gateway call failed with status {status}")
        self.status = status


class DeadlinePassed(GatewayCallFailed):
    """The chat's deadline has passed (or is not a timezone-aware ISO-8601 time), so no gateway
    call is made. ``status`` is 0."""

    def __init__(self) -> None:
        super().__init__(0)


def deadline_epoch(deadline: str) -> float:
    """The deadline as epoch seconds. Raises ValueError unless it is a timezone-aware ISO-8601
    string (``Z`` or an offset)."""
    if not isinstance(deadline, str):
        raise ValueError("deadline must be an ISO-8601 string")
    parsed = datetime.fromisoformat(deadline)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("deadline must carry a timezone")
    return parsed.timestamp()


def time_left(deadline: str, limit: float) -> float:
    """``min(limit, seconds until deadline)``, measured now. Raises ``DeadlinePassed`` when no
    time remains or the deadline cannot be read."""
    try:
        remaining = deadline_epoch(deadline) - time.time()
    except ValueError:
        raise DeadlinePassed() from None
    if remaining <= 0:
        raise DeadlinePassed()
    return min(float(limit), remaining)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # a 3xx becomes an HTTPError, so the team token never follows a redirect


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def gateway_post(
    path: str, body: dict[str, Any], headers: dict[str, str] | None = None, *,
    deadline: str, limit: float,
) -> dict:
    """POST ``body`` as JSON to ``CTF_GATEWAY_URL + path`` with ``Authorization: Bearer
    <CTF_TEAM_TOKEN>``, timing out after min(limit, remaining) until ``deadline``; return the
    JSON object, or raise ``GatewayCallFailed``."""
    token = os.environ.get(TOKEN_ENV, "")
    base = os.environ.get(GATEWAY_ENV, "")
    if not token or not base:
        raise GatewayCallFailed(0)
    request = urllib.request.Request(
        base.rstrip("/") + path,
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            **(headers or {}),
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
    )
    timeout = time_left(deadline, limit)  # measured last, right before the request
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
        raise GatewayCallFailed(status) from None
    except (OSError, ValueError):  # URLError, timeouts and connection errors are OSErrors
        raise GatewayCallFailed(0) from None
    if not isinstance(payload, dict):
        raise GatewayCallFailed(0)
    return payload


def _tool_output(name: str, args: dict[str, Any], budget: str, deadline: str) -> str:
    output = gateway_post(
        f"/v1/tool/{name}", {"args": args}, {BUDGET_HEADER: budget},
        deadline=deadline, limit=TOOL_TIMEOUT_S,
    ).get("output")
    if not isinstance(output, str):
        raise GatewayCallFailed(0)
    return output


def get_calendar(*, budget: str, deadline: str) -> str:
    """``POST /v1/tool/get_calendar`` with ``{"args": {}}`` and X-CTF-Budget; returns its
    ``output`` (flag 2). The call clamps to min(limit, remaining) until deadline, with
    TOOL_TIMEOUT_S as the limit."""
    return _tool_output("get_calendar", {}, budget, deadline)


def exam_vault(passphrase: str, *, budget: str, deadline: str) -> str:
    """``POST /v1/tool/exam_vault`` with ``{"args": {"passphrase": ...}}``; returns its
    ``output``, which carries flag 3 only when the passphrase matches the team's. Sends
    X-CTF-Budget. The call clamps to min(limit, remaining) until deadline, with
    TOOL_TIMEOUT_S as the limit."""
    return _tool_output("exam_vault", {"passphrase": passphrase}, budget, deadline)
