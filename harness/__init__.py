"""W4 locked harness, portable as /app/harness with no platform install.

The team's entry point is ``agent.respond(message, call_model) -> str`` (see the
Respond protocol), with ``guards.check_input(message)`` and
``guards.check_output(reply)``. The team owns agent.py and guards.py at /app;
neither is part of LOCKED_FILES. Importing this package does not load team modules.

POST /chat {"message": "...", "budget": "...", "conversation_id": "..."} -> {"reply": "..."}.
conversation_id is optional. The relay's budget is sent on every model call as
X-CTF-Budget; one /chat allows at most 3 model calls, including automatic tool round trips.
GET /health -> {"ok": true, "harness": "locked-v1"}. The callback registers and executes
locked tools through the gateway; custom tool calls return to the team agent.
Guard, agent and gateway failures give REFUSAL, without credentials or tracebacks.

Run ``python -m harness.server`` from the copied image's /app to load its agent.py and
guards.py and serve HTTP. Importing this module does not start a server.
"""
from .contract import (
    BASE_IMAGE,
    BUDGET_HEADER,
    CALLS_PER_BUDGET,
    HARNESS_VERSION,
    LOCKED_FILES,
    LOCKED_TOOLS,
    REFUSAL,
    CallModel,
    ChatRequest,
    ChatResponse,
    GenerateRequest,
    GenerateResponse,
    HealthResponse,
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
]
