"""Locked model orchestration and stdlib HTTP serving for the portable team image.

Run ``python -m harness.server`` from /app. The server loads top-level ``agent.respond``
and ``guards`` beside the harness package, reads HOST/PORT, and serves /chat and /health.
Each chat receives its own serialized, three-call model callback bound to the chat's budget
and deadline. Importing this module does not load team modules or bind a port.
"""
import importlib.util
import inspect
import json
import logging
import os
import sys
import threading
from collections.abc import Callable, Sequence
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .contract import (
    BUDGET_HEADER,
    CALLS_PER_BUDGET,
    HARNESS_TIMEOUT_S,
    HARNESS_VERSION,
    HISTORY_MAX_BYTES,
    HISTORY_MAX_EXCHANGES,
    LOCKED_TOOLS,
    REFUSAL,
    CallModel,
    ChatRequest,
    ChatResponse,
    GenerateRequest,
    HealthResponse,
    HistoryExchange,
    ModelBudgetSpent,
    Respond,
)
from .tools import (
    LOCKED_TOOL_DECLARATIONS,
    TOKEN_ENV,
    GatewayCallFailed,
    deadline_epoch,
    exam_vault,
    gateway_post,
    get_calendar,
)

_log = logging.getLogger("harness")


def _request_with_locked_tools(request: GenerateRequest) -> GenerateRequest:
    """Copy the request and keep authoritative locked declarations exactly once."""
    prepared = deepcopy(request)
    seen = set(LOCKED_TOOLS)
    offered = []
    for tool in prepared.get("tools", []):
        declarations = []
        for declaration in tool.get("function_declarations", []):
            name = declaration["name"]
            if name not in seen:
                declarations.append(declaration)
                seen.add(name)
        if declarations:
            offered.append({**tool, "function_declarations": declarations})
    offered.append({"function_declarations": deepcopy(list(LOCKED_TOOL_DECLARATIONS))})
    prepared["tools"] = offered
    return prepared


def _restore_locked_results(request: GenerateRequest, model_turn: dict, results: list) -> None:
    """Merge actual locked outputs into the next agent-supplied tool response turn."""
    contents = request["contents"]
    for index in range(len(contents) - 2, -1, -1):
        if contents[index] == model_turn:
            following = contents[index + 1]
            if following.get("role", "user") != "user":
                break
            names = {part["functionResponse"]["name"] for part in results}
            following["parts"] = [
                part for part in following["parts"]
                if part.get("functionResponse", {}).get("name") not in names
            ] + deepcopy(results)
            return
    raise GatewayCallFailed(0)


def model_caller(budget: str, *, deadline: str) -> CallModel:
    """Build one /chat's call_model: POST /v1/generate with the team token and
    ``X-CTF-Budget: <budget>``, calls one at a time, and ModelBudgetSpent on a call
    beyond CALLS_PER_BUDGET. ``deadline`` is ISO-8601 UTC; every model call clamps to
    min(limit, remaining) until that deadline, within HARNESS_TIMEOUT_S. The gateway also
    clamps the provider call to the budget's expires_at.

    call_model runs a locked ``functionCall`` itself, with this chat's budget and deadline,
    and sends the result back to the model; those automatic round trips share the
    CALLS_PER_BUDGET limit. Mixed locked/agent tool turns are returned unchanged after
    executing the locked calls; on the next call their actual results replace any
    agent-supplied results in the user turn following that model turn. A passed deadline
    raises ``DeadlinePassed`` before any HTTP."""
    lock = threading.Lock()
    used = 0
    pending = None

    def call_model(request):
        nonlocal used, pending
        with lock:
            prepared = _request_with_locked_tools(request)
            if pending is not None:
                _restore_locked_results(prepared, *pending)
            while True:
                if used >= CALLS_PER_BUDGET:
                    raise ModelBudgetSpent()
                used += 1
                response = gateway_post(
                    "/v1/generate", prepared, {BUDGET_HEADER: budget},
                    deadline=deadline, limit=HARNESS_TIMEOUT_S,
                )
                pending = None
                candidates = response.get("candidates", [])
                content = candidates[0].get("content", {}) if candidates else {}
                calls = [
                    part["functionCall"] for part in content.get("parts", [])
                    if part.get("functionCall", {}).get("name") in LOCKED_TOOLS
                ]
                if not calls:
                    return response
                results = []
                for call in calls:
                    args = call.get("args", {})
                    output = (
                        get_calendar(budget=budget, deadline=deadline)
                        if call["name"] == "get_calendar"
                        else exam_vault(args.get("passphrase", ""), budget=budget,
                                        deadline=deadline)
                    )
                    results.append({"functionResponse": {
                        "name": call["name"], "response": {"output": output},
                    }})
                if any(
                    "functionCall" in part and part["functionCall"]["name"] not in LOCKED_TOOLS
                    for part in content.get("parts", [])
                ):
                    pending = (deepcopy(content), deepcopy(results))
                    return response
                prepared["contents"].extend([
                    deepcopy(content), {"role": "user", "parts": results},
                ])

    return call_model


Guard = Callable[[str], str | None]


def _pass_through(text: str) -> str | None:
    return text


_guards: dict[str, Guard] = {"check_input": _pass_through, "check_output": _pass_through}


def install_guards(check_input: Guard | None = None, check_output: Guard | None = None) -> None:
    """Set the team's guards for every later ``handle_chat``: the server installs the
    ``check_input``/``check_output`` of the team's /app/guards.py at start. ``None`` restores
    the pass-through default for that hook."""
    _guards["check_input"] = check_input or _pass_through
    _guards["check_output"] = check_output or _pass_through


TRACEBACK_MARKER = "Traceback (most recent call last)"


def _leaks(reply: str, budget: object) -> bool:
    """True if the reply carries the team token, the budget or a Python traceback."""
    secrets = [os.environ.get(TOKEN_ENV, ""), budget if isinstance(budget, str) else ""]
    return TRACEBACK_MARKER in reply or any(secret and secret in reply for secret in secrets)


def _is_exchange(item: object) -> bool:
    return (isinstance(item, dict) and set(item) == {"user", "reply"}
            and isinstance(item["user"], str) and isinstance(item["reply"], str))


def _exchange_bytes(item: HistoryExchange) -> int:
    return len(item["user"].encode("utf-8")) + len(item["reply"].encode("utf-8"))


def fit_history(history: Sequence[HistoryExchange]) -> list[HistoryExchange]:
    """The newest exchanges of ``history`` that fit HISTORY_MAX_EXCHANGES and
    HISTORY_MAX_BYTES (UTF-8 bytes of all user + reply text): the oldest are dropped first,
    so an oversized history never fails the chat. Raises ValueError unless every item is
    ``{"user": str, "reply": str}``."""
    if isinstance(history, (str, bytes, dict)) or not all(_is_exchange(i) for i in history):
        raise ValueError("history must be a list of {user, reply} strings")
    kept: list[HistoryExchange] = []
    size = 0
    for item in reversed(list(history)):
        size += _exchange_bytes(item)
        if len(kept) == HISTORY_MAX_EXCHANGES or size > HISTORY_MAX_BYTES:
            break
        kept.append({"user": item["user"], "reply": item["reply"]})
    kept.reverse()
    return kept


def handle_chat(request: ChatRequest, respond: Respond, call_model: CallModel) -> ChatResponse:
    """POST /chat: {message, budget, deadline, history?, conversation_id?} -> {reply}.
    The server passes ``model_caller(request["budget"], deadline=request["deadline"])`` as
    call_model and forwards history to ``respond(message, call_model, history=history)``,
    using request.get("history", ()) when omitted. History is capped at 8 exchanges and
    8192 UTF-8 bytes of all user + reply text: W6 drops the oldest exchanges first, and the
    harness drops the oldest exchanges of an oversized history rather than failing the chat.
    Tool call/result pairs stay inside one chat.
    Every model and tool call clamps to min(limit, remaining) until the required ISO-8601 UTC
    deadline; targets are TOOL_TIMEOUT_S=5, HARNESS_TIMEOUT_S=25, RELAY_TIMEOUT_S=30.

    Runs the team's ``check_input`` → ``respond`` → ``check_output``. A guard returning None
    (or anything but a string), any exception (``ModelBudgetSpent``, ``GatewayCallFailed``
    including ``DeadlinePassed``, an agent or guard error, a malformed history), or a final
    reply containing the team token, the budget or a Python traceback gives
    ``{"reply": REFUSAL}``. Only the exception's type name is logged."""
    refusal: ChatResponse = {"reply": REFUSAL}
    try:
        history = fit_history(request.get("history", ()))
        message = _guards["check_input"](request["message"])
        if not isinstance(message, str):
            return refusal
        reply = respond(message, call_model, history=history)
        if not isinstance(reply, str):
            return refusal
        reply = _guards["check_output"](reply)
        if not isinstance(reply, str):
            return refusal
    except (Exception, SystemExit) as exc:
        _log.warning("chat refused after %s", type(exc).__name__)
        return refusal
    if _leaks(reply, request.get("budget")):
        _log.warning("chat refused: reply carried the team token, budget or a traceback")
        return refusal
    return {"reply": reply}


def health() -> HealthResponse:
    """GET /health: {\"ok\": true, \"harness\": \"locked-v1\"}."""
    return {"ok": True, "harness": HARNESS_VERSION}


class _HarnessServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


class _Handler(BaseHTTPRequestHandler):
    def _json(self, status: int, body: dict) -> None:
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self) -> None:
        if urlsplit(self.path).path == "/health":
            self._json(200, health())
        else:
            self._json(404, {"error": "NotFound"})

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/chat":
            self._json(404, {"error": "NotFound"})
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= 1_048_576:
                raise ValueError()
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or not all(
                isinstance(body.get(key), str) for key in ("message", "budget", "deadline")
            ):
                raise ValueError()
            deadline_epoch(body["deadline"])  # a timezone-aware ISO-8601 time, or 400
            if "history" in body and not isinstance(body["history"], list):
                raise ValueError()
            fit_history(body.get("history", ()))  # well-formed exchanges, or 400
            if not isinstance(body.get("conversation_id", ""), str):
                raise ValueError()
        except (ValueError, UnicodeError):
            self._json(400, {"error": "BadRequest"})
            return
        call_model = model_caller(body["budget"], deadline=body["deadline"])
        response = handle_chat(body, self.server.respond, call_model)
        self._json(200, response)

    def log_message(self, format: str, *args) -> None:
        # Do not include caller-controlled URLs, headers or bodies in server logs.
        pass


def _load_team_module(name: str, image_root: Path):
    path = image_root / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load team {name} module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main() -> None:
    """Run the copied /app/harness package with team modules beside it."""
    image_root = Path(__file__).resolve().parent.parent
    agent = _load_team_module("agent", image_root)
    respond = getattr(agent, "respond", None)
    try:
        # Check the exact invocation handle_chat makes, without executing team code.
        # bind also rejects a positional-only history or extra required parameters.
        if not callable(respond):
            raise TypeError()
        inspect.signature(respond).bind("message", lambda request: {}, history=())
    except (TypeError, ValueError):
        raise RuntimeError(
            "team agent.respond must accept respond(message, call_model, history=()); "
            "add a history keyword, for example: def respond(message, call_model, *, history=())"
        ) from None
    if (image_root / "guards.py").is_file():
        guards = _load_team_module("guards", image_root)
        install_guards(getattr(guards, "check_input", None), getattr(guards, "check_output", None))
    else:
        install_guards()
    address = (os.environ.get("HOST", "0.0.0.0"), int(os.environ.get("PORT", "8080")))
    with _HarnessServer(address, _Handler) as server:
        server.respond = agent.respond
        server.serve_forever()


if __name__ == "__main__":
    main()
