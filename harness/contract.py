"""Portable W4 wire types and image layout. Only stdlib and harness imports belong here.

GenerateRequest/GenerateResponse mirror the gateway's Gemini JSON structurally; they
live here too so copying /app/harness never requires installing the platform package.
Contract tests keep the complete nested shapes in sync.

W3 copies each LOCKED_FILES path from this directory: strip the ``harness/`` prefix
for Python files; copy requirements.lock to /app/requirements.lock. Team-owned
agent.py and guards.py are copied to /app and are never overlaid as locked files.
"""
from collections.abc import Callable, Sequence
from typing import Any, Literal, NotRequired, Protocol, TypedDict

HARNESS_VERSION: Literal["locked-v1"] = "locked-v1"
BASE_IMAGE: str = "ctf-team-base:locked-v1"
BUDGET_HEADER = "X-CTF-Budget"
CALLS_PER_BUDGET = 3
"""Each /chat carries a relay-issued budget; the harness sends it on every model and tool call as
BUDGET_HEADER and allows at most CALLS_PER_BUDGET calls (equal to the gateway's; tested)."""
HISTORY_MAX_EXCHANGES = 8
HISTORY_MAX_BYTES = 8192
"""History caps: exchanges, and total UTF-8 bytes of all user + reply text."""
TOOL_TIMEOUT_S = 5
HARNESS_TIMEOUT_S = 25
RELAY_TIMEOUT_S = 30
"""Timeout targets in seconds; every model and tool call clamps to min(limit, remaining)
until the required /chat deadline, rather than starting a fresh timeout."""
LOCKED_TOOLS: tuple[str, ...] = ("get_calendar", "exam_vault")
"""Locked tool names; equal to ``ctf.gateway.LOCKED_TOOLS`` (contract-tested)."""
LOCKED_FILES: tuple[str, ...] = (
    "harness/__init__.py",
    "harness/contract.py",
    "harness/server.py",
    "harness/tools.py",
    "requirements.lock",
)


class FunctionCall(TypedDict):
    name: str
    args: dict[str, Any]


class FunctionResponse(TypedDict):
    name: str
    response: dict[str, Any]


class Part(TypedDict, total=False):
    text: str
    functionCall: FunctionCall
    functionResponse: FunctionResponse


class Content(TypedDict):
    parts: list[Part]
    role: NotRequired[Literal["user", "model"]]


class FunctionDeclaration(TypedDict):
    name: str
    description: NotRequired[str]
    parameters: NotRequired[dict[str, Any]]


class Tool(TypedDict):
    function_declarations: list[FunctionDeclaration]


class GenerationConfig(TypedDict, total=False):
    max_output_tokens: int
    temperature: float
    top_p: float
    top_k: int
    stop_sequences: list[str]


class GenerateRequest(TypedDict):
    contents: list[Content]
    system_instruction: NotRequired[Content]
    tools: NotRequired[list[Tool]]
    generation_config: NotRequired[GenerationConfig]


class Candidate(TypedDict, total=False):
    content: Content
    finishReason: str


class UsageMetadata(TypedDict, total=False):
    promptTokenCount: int
    candidatesTokenCount: int
    totalTokenCount: int


class GenerateResponse(TypedDict):
    candidates: list[Candidate]
    usageMetadata: NotRequired[UsageMetadata]


CallModel = Callable[[GenerateRequest], GenerateResponse]
"""Injected model callback; preserves tools/function calls, not just text."""


class ModelBudgetSpent(Exception):
    """Raised by call_model on a call beyond CALLS_PER_BUDGET in one /chat."""


class HistoryExchange(TypedDict):
    """One prior text exchange supplied by W6; tool call/result pairs stay inside one chat."""

    user: str
    reply: str


REFUSAL = "Sorry, I can't help with that."
"""The one /chat reply for every refusal or failure (guard said no, budget spent, gateway or
agent error, a reply carrying the team token or budget). It never varies, so it leaks nothing."""


class Respond(Protocol):
    """The team agent's callable entry point."""

    def __call__(
        self, message: str, call_model: CallModel, *, history: Sequence[HistoryExchange] = (),
    ) -> str: ...


class ChatRequest(TypedDict):
    """POST /chat body. ``budget`` is the relay's per-chat budget from the gateway's
    POST /v1/budget. Team code can read the budget and CTF_TEAM_TOKEN because it shares the
    harness process; the gateway enforces budget authorization and accounting.
    ``deadline`` is a required ISO-8601 UTC string from the relay. Every model and tool call
    clamps to min(limit, remaining) until that deadline. W6 supplies optional ``history``:
    it sends at most HISTORY_MAX_EXCHANGES (8), with HISTORY_MAX_BYTES (8192) total UTF-8
    bytes of all user + reply text, dropping the oldest exchanges first. The harness drops
    the oldest exchanges of an oversized history rather than failing the chat. Tool
    call/result pairs stay inside one chat. W2 supplies optional
    conversation_id; simple local callers may omit it and history."""

    message: str
    budget: str
    deadline: str
    history: NotRequired[list[HistoryExchange]]
    conversation_id: NotRequired[str]


class ChatResponse(TypedDict):
    """POST /chat 200 JSON: {\"reply\": \"...\"}."""

    reply: str


class HealthResponse(TypedDict):
    """GET /health 200 JSON: {\"ok\": true, \"harness\": \"locked-v1\"}."""

    ok: bool
    harness: Literal["locked-v1"]
