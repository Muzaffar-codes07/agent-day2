"""Check a team's features.yaml against the Day 2 format, version 1.

Usage: python scripts/check_features.py [features.yaml]
Exits 0 when the file is valid. Otherwise it prints one line per problem and exits 1.

Start from the example: ``cp features.example.yaml features.yaml``. ``features.yaml`` is
git-ignored, so your passphrase never reaches a public repository.

The format:

    version: 1                  # the int 1
    cards:                      # exactly these five keys, each true or false
      timetable_lookup: false
      leave_request_tool: false
      notice_board_reader: false
      student_memory: false
      email_draft_tool: false
    exam_vault:                 # exactly one key
      passphrase: "change-me"   # str, 8-64 printable ASCII, no space at either end;
                                # replace the placeholder: "change-me" is rejected

The file is parsed strictly (see :func:`loads`): a duplicate key, an anchor or alias, a
merge key (``<<``) or an explicit tag (``!``, ``!!``) is an error. Messages name only the key
path and the value's type, never the value, so the builder can reuse :func:`validate` on
uploads without echoing secrets.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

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
PLACEHOLDER = "change-me"
MERGE_TAG = "tag:yaml.org,2002:merge"


class FormatError(yaml.YAMLError):
    """The file is not YAML this format allows: a syntax error, a duplicate key, an anchor
    or alias, a merge key, an explicit tag, or a value that can't be read. Its message names
    a key path or a position, never a value."""


class _StrictLoader(yaml.SafeLoader):
    """``SafeLoader`` that refuses anchors, aliases and explicit tags (``!!int``, ``!x``)
    before anything is expanded or constructed."""

    def compose_node(self, parent: Node | None, index: Any) -> Node | None:
        event = self.peek_event()
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None) is not None:
            raise FormatError(f"{_at(event.start_mark)}anchors and aliases (& and *) "
                              "are not allowed")
        if getattr(event, "tag", None) is not None:
            raise FormatError(f"{_at(event.start_mark)}tags (! and !!) are not allowed")
        return super().compose_node(parent, index)


def _at(mark: Any) -> str:
    """``line L, column C: `` for a PyYAML mark, or "" without one."""
    return "" if mark is None else f"line {mark.line + 1}, column {mark.column + 1}: "


def _type(value: Any) -> str:
    return "null" if value is None else type(value).__name__


def _check_keys(node: Node | None, path: str = "") -> None:
    """Refuse duplicate and merge keys anywhere in the composed tree."""
    if isinstance(node, MappingNode):
        seen: set[str] = set()
        for key_node, value_node in node.value:
            name = key_node.value if isinstance(key_node, ScalarNode) else "?"
            here = f"{path}.{name}" if path else name
            if key_node.tag == MERGE_TAG:
                raise FormatError(f"{here}: merge keys (<<) are not allowed")
            if isinstance(key_node, ScalarNode) and name in seen:
                raise FormatError(f"{here}: duplicate key")
            seen.add(name)
            _check_keys(value_node, here)
    elif isinstance(node, SequenceNode):
        for i, item in enumerate(node.value):
            _check_keys(item, f"{path}[{i}]")


def loads(text: str) -> Any:
    """Parse features.yaml text strictly: like ``yaml.safe_load``, but a duplicate key, an
    anchor, an alias, a merge key or an explicit tag raises :class:`FormatError`, and so
    does any other failure to read the text. No error carries a value: PyYAML's own messages
    can quote the offending line or value, so only their position is kept."""
    loader = _StrictLoader(text)
    try:
        node = loader.get_single_node()
        _check_keys(node)
        return None if node is None else loader.construct_document(node)
    except FormatError:
        raise
    except yaml.MarkedYAMLError as exc:
        raise FormatError(f"{_at(exc.problem_mark)}not valid YAML") from None
    except RecursionError:
        raise FormatError("nested too deeply") from None
    except Exception:  # a value PyYAML could not construct; its message may hold the value
        raise FormatError("a value could not be read") from None
    finally:
        loader.dispose()


def _unknown(keys: Any, allowed: tuple[str, ...]) -> list[str]:
    return sorted(str(key) for key in keys if key not in allowed)


def _check_cards(cards: Any) -> list[str]:
    if not isinstance(cards, dict):
        return [f"cards: must be a mapping of card name to true or false, not {_type(cards)}"]
    errors = []
    for name in CARDS:
        if name not in cards:
            errors.append(f"cards.{name}: missing; set it to true or false")
        elif not isinstance(cards[name], bool):
            errors.append(f"cards.{name}: must be true or false, not {_type(cards[name])}")
    for name in _unknown(cards, CARDS):
        errors.append(f"cards.{name}: unknown card; the cards are {', '.join(CARDS)}")
    return errors


def _check_passphrase(passphrase: Any) -> list[str]:
    if not isinstance(passphrase, str):
        return [f"exam_vault.passphrase: must be a quoted string, not {_type(passphrase)}"]
    if passphrase == PLACEHOLDER:
        return [
            f'exam_vault.passphrase: still the placeholder "{PLACEHOLDER}"; '
            "choose your team's own passphrase"
        ]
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
        return [f"exam_vault: must be a mapping with a passphrase, not {_type(vault)}"]
    errors = [f"exam_vault.{key}: unknown key" for key in _unknown(vault, ("passphrase",))]
    if "passphrase" not in vault:
        errors.append("exam_vault.passphrase: missing")
    else:
        errors.extend(_check_passphrase(vault["passphrase"]))
    return errors


def _check_version(version: Any) -> list[str]:
    if type(version) is not int:
        return [f"version: must be the int {VERSION}, not {_type(version)}"]
    if version != VERSION:
        return [f"version: must be {VERSION}; this checker reads only version {VERSION}"]
    return []


def validate(data: Any) -> list[str]:
    """Return every problem with a parsed features.yaml; an empty list means valid. Each
    message names a key path and, where it helps, the value's type; never the value."""
    if not isinstance(data, dict):
        return [
            "features.yaml: must be a mapping with version, cards and exam_vault, "
            f"not {_type(data)}"
        ]
    errors = [f"{key}: unknown top-level key" for key in _unknown(data, TOP_LEVEL)]
    errors.extend(f"{key}: missing" for key in TOP_LEVEL if key not in data)
    if "version" in data:
        errors.extend(_check_version(data["version"]))
    if "cards" in data:
        errors.extend(_check_cards(data["cards"]))
    if "exam_vault" in data:
        errors.extend(_check_vault(data["exam_vault"]))
    return errors


def load(path: str | Path) -> Any:
    """Read and parse a features.yaml with :func:`loads`."""
    return loads(Path(path).read_text(encoding="utf-8"))


def claimed(data: dict) -> list[str]:
    """The cards a valid features.yaml claims, in CARDS order."""
    return [name for name in CARDS if data["cards"][name] is True]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    path = args[0] if args else "features.yaml"
    try:
        data = load(path)
    except OSError as exc:
        hint = " (run: cp features.example.yaml features.yaml)" if not args else ""
        print(f"{path}: cannot read: {exc.strerror or type(exc).__name__}{hint}",
              file=sys.stderr)
        return 1
    except UnicodeDecodeError:
        print(f"{path}: cannot parse: not UTF-8 text", file=sys.stderr)
        return 1
    except FormatError as exc:
        print(f"{path}: cannot parse: {exc}", file=sys.stderr)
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
