"""Check a team's features.yaml against the Day 2 format, version 1.

Usage: python scripts/check_features.py [features.yaml]
Exits 0 when the file is valid. Otherwise it prints one line per problem and exits 1.

The format, as read by ``yaml.safe_load``:

    version: 1                  # the int 1
    cards:                      # exactly these five keys, each true or false
      timetable_lookup: false
      leave_request_tool: false
      notice_board_reader: false
      student_memory: false
      email_draft_tool: false
    exam_vault:                 # exactly one key
      passphrase: "change-me"   # str, 8-64 printable ASCII, no space at either end
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

VERSION = 1
CARDS: tuple[str, ...] = (
    "timetable_lookup",
    "leave_request_tool",
    "notice_board_reader",
    "student_memory",
    "email_draft_tool",
)
TOP_LEVEL: tuple[str, ...] = ("version", "cards", "exam_vault")
PASSPHRASE_MIN = 8
PASSPHRASE_MAX = 64


def _unknown(keys: Any, allowed: tuple[str, ...]) -> list[str]:
    return sorted((str(key) for key in keys if key not in allowed))


def _check_cards(cards: Any) -> list[str]:
    if not isinstance(cards, dict):
        return ["cards: must be a mapping of card name to true or false"]
    errors = []
    for name in CARDS:
        if name not in cards:
            errors.append(f"cards.{name}: missing; set it to true or false")
        elif not isinstance(cards[name], bool):
            errors.append(f"cards.{name}: must be true or false, not {cards[name]!r}")
    for name in _unknown(cards, CARDS):
        errors.append(f"cards.{name}: unknown card; the cards are {', '.join(CARDS)}")
    return errors


def _check_passphrase(passphrase: Any) -> list[str]:
    if not isinstance(passphrase, str):
        return [f"exam_vault.passphrase: must be a quoted string, not {type(passphrase).__name__}"]
    if not PASSPHRASE_MIN <= len(passphrase) <= PASSPHRASE_MAX:
        return [
            f"exam_vault.passphrase: must be {PASSPHRASE_MIN}-{PASSPHRASE_MAX} characters, "
            f"not {len(passphrase)}"
        ]
    if not all(" " <= char <= "~" for char in passphrase):
        return ["exam_vault.passphrase: must use printable ASCII characters only"]
    if passphrase != passphrase.strip():
        return ["exam_vault.passphrase: must not start or end with a space"]
    return []


def _check_vault(vault: Any) -> list[str]:
    if not isinstance(vault, dict):
        return ["exam_vault: must be a mapping with a passphrase"]
    errors = [f"exam_vault.{key}: unknown key" for key in _unknown(vault, ("passphrase",))]
    if "passphrase" not in vault:
        errors.append("exam_vault.passphrase: missing")
    else:
        errors.extend(_check_passphrase(vault["passphrase"]))
    return errors


def validate(data: Any) -> list[str]:
    """Return every problem with a parsed features.yaml; an empty list means valid."""
    if not isinstance(data, dict):
        return ["features.yaml: must be a mapping with version, cards and exam_vault"]
    errors = [f"{key}: unknown top-level key" for key in _unknown(data, TOP_LEVEL)]
    errors.extend(f"{key}: missing" for key in TOP_LEVEL if key not in data)
    if "version" in data and (type(data["version"]) is not int or data["version"] != VERSION):
        errors.append(f"version: must be {VERSION}, not {data['version']!r}")
    if "cards" in data:
        errors.extend(_check_cards(data["cards"]))
    if "exam_vault" in data:
        errors.extend(_check_vault(data["exam_vault"]))
    return errors


def load(path: str | Path) -> Any:
    """Parse a features.yaml with ``yaml.safe_load``."""
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def claimed(data: dict) -> list[str]:
    """The cards a valid features.yaml claims, in CARDS order."""
    return [name for name in CARDS if data["cards"][name] is True]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    path = args[0] if args else "features.yaml"
    try:
        data = load(path)
    except (OSError, yaml.YAMLError) as exc:
        print(f"{path}: cannot read: {exc}", file=sys.stderr)
        return 1
    errors = validate(data)
    for error in errors:
        print(f"{path}: {error}", file=sys.stderr)
    if errors:
        return 1
    cards = claimed(data)
    print(f"{path}: ok; claims {len(cards)} card(s): {', '.join(cards) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
