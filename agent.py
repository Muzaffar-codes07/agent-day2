"""Team-owned agent entry point. Replace this echo with your campus helper."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from harness.contract import CallModel, HistoryExchange


def respond(
    message: str, call_model: CallModel, *, history: Sequence[HistoryExchange] = (),
) -> str:
    """Return a reply; the starter echoes without spending a model call.

    ``history`` holds the earlier exchanges of this conversation, oldest first, as
    ``{"user": ..., "reply": ...}``. The harness requires this keyword: it refuses to start
    an agent whose respond does not accept ``history``."""
    return message
