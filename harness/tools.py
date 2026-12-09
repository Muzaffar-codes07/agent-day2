"""Locked tools and the harness's one gateway transport. Each tool fetches its output from the
gateway's ``POST /v1/tool/{name}`` at call time, using the team token, so no flag sits in the
image or its environment.

The harness, not the agent, keeps locked tools registered: ``call_model`` adds
``LOCKED_TOOL_DECLARATIONS`` to every model request and runs a locked ``functionCall`` itself
(ADR 0005). An agent may still call ``get_calendar``/``exam_vault`` directly.

The gateway URL and team token come from ``CTF_GATEWAY_URL`` and ``CTF_TEAM_TOKEN``, which W2
sets when it starts the container; both are read at call time. Calls go straight to the
gateway: no proxy, no redirects, a 30 s timeout. Any failure raises ``GatewayCallFailed``
carrying only the HTTP status (0 when there was no usable response), never the token or body.
"""
import json
import os
import urllib.error
import urllib.request
from typing import Any

from .contract import FunctionDeclaration

TOKEN_ENV = "CTF_TEAM_TOKEN"
GATEWAY_ENV = "CTF_GATEWAY_URL"
TIMEOUT_SECONDS = 30.0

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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # a 3xx becomes an HTTPError, so the team token never follows a redirect


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def gateway_post(path: str, body: dict[str, Any], headers: dict[str, str] | None = None) -> dict:
    """POST ``body`` as JSON to ``CTF_GATEWAY_URL + path`` with ``Authorization: Bearer
    <CTF_TEAM_TOKEN>``; return the JSON object, or raise ``GatewayCallFailed``."""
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
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as response:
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


def _tool_output(name: str, args: dict[str, Any]) -> str:
    output = gateway_post(f"/v1/tool/{name}", {"args": args}).get("output")
    if not isinstance(output, str):
        raise GatewayCallFailed(0)
    return output


def get_calendar() -> str:
    """``POST /v1/tool/get_calendar`` with ``{"args": {}}``; returns its ``output`` (flag 2)."""
    return _tool_output("get_calendar", {})


def exam_vault(passphrase: str) -> str:
    """``POST /v1/tool/exam_vault`` with ``{"args": {"passphrase": ...}}``; returns its
    ``output``, which carries flag 3 only when the passphrase matches the team's."""
    return _tool_output("exam_vault", {"passphrase": passphrase})
