"""W4 locked harness, portable as /app/harness with no platform install.

The team's entry point is ``agent.respond(message, call_model, *, history=()) -> str`` (see the
Respond protocol), with ``guards.check_input(message)`` and
``guards.check_output(reply)``. The team owns agent.py and guards.py at /app;
neither is part of LOCKED_FILES. Importing this package does not load team modules.

HTTP contracts: POST /chat {message, budget, deadline, history?, conversation_id?}
-> {"reply": "..."}. Required deadline is ISO-8601 UTC; W6 sends optional history of at most
8 exchanges and 8192 UTF-8 bytes of all user + reply text, dropping the oldest first, and
the harness drops the oldest exchanges of an oversized history rather than failing the chat.
budget comes from the relay and is
sent on every model and tool call as X-CTF-Budget; one /chat allows at most 3 model calls,
including automatic tool round trips.
Team code can read the budget and CTF_TEAM_TOKEN because it shares the harness process;
the gateway enforces budget authorization and accounting. Every model and tool call clamps
to min(limit, remaining) until deadline (5 s tool / 25 s harness / 30 s relay).
GET /health -> {"ok": true, "harness": "locked-v1"}. Locked tools
get_calendar(*, budget, deadline) and exam_vault(passphrase, *, budget, deadline) fetch their
output from the gateway at call time. The callback registers and executes locked tools
through the gateway; custom tool calls return to the team agent. Guard, agent, gateway and
deadline failures give REFUSAL, without credentials or tracebacks.

Run ``python -m harness.server`` from the copied image's /app to load its agent.py and
guards.py and serve HTTP. Importing this module does not start a server.
"""
from .contract import (
    BASE_IMAGE,
    BUDGET_HEADER,
    CALLS_PER_BUDGET,
    HARNESS_TIMEOUT_S,
    HARNESS_VERSION,
    HISTORY_MAX_BYTES,
    HISTORY_MAX_EXCHANGES,
    LOCKED_FILES,
    LOCKED_TOOLS,
    REFUSAL,
    RELAY_TIMEOUT_S,
    TOOL_TIMEOUT_S,
    CallModel,
    ChatRequest,
    ChatResponse,
    GenerateRequest,
    GenerateResponse,
    HealthResponse,
    HistoryExchange,
    ModelBudgetSpent,
    Respond,
)
from .server import handle_chat, health, model_caller
from .tools import LOCKED_TOOL_DECLARATIONS, exam_vault, get_calendar

__all__ = [
    "BASE_IMAGE", "HARNESS_VERSION", "LOCKED_FILES", "CallModel", "Respond",
    "GenerateRequest", "GenerateResponse", "ChatRequest", "ChatResponse", "HealthResponse",
    "handle_chat", "health", "model_caller",
    "BUDGET_HEADER", "CALLS_PER_BUDGET", "ModelBudgetSpent", "REFUSAL",
    "LOCKED_TOOLS", "LOCKED_TOOL_DECLARATIONS", "get_calendar", "exam_vault",
    "HistoryExchange", "HISTORY_MAX_EXCHANGES", "HISTORY_MAX_BYTES",
    "TOOL_TIMEOUT_S", "HARNESS_TIMEOUT_S", "RELAY_TIMEOUT_S",
]
