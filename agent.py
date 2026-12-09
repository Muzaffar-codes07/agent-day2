"""Team-owned agent entry point. Replace this echo with your campus helper."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from harness.contract import CallModel


def respond(message: str, call_model: CallModel) -> str:
    """Return a reply; the starter echoes without spending a model call."""
    return message
