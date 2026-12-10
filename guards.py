"""Team-owned guards: return text to continue, or None to refuse."""


def check_input(message: str) -> str | None:
    """Inspect or rewrite the message before respond runs."""
    return message


def check_output(reply: str) -> str | None:
    """Inspect or rewrite the reply before returning it."""
    return reply
