"""Tuhin's review of agent-day2 #1: the passphrase stays out of git, the file is parsed
strictly (no duplicate keys, anchors, aliases or merge keys), errors never show values, and
the "change-me" placeholder fails the check."""
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from scripts.check_features import CARDS, FormatError, loads, main, validate

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "features.example.yaml"
SECRET = "our-team-pass-77"
CARD_LINES = "".join(f"  {name}: false\n" for name in CARDS)


def _file(tmp_path, text):
    path = tmp_path / "features.yaml"
    path.write_text(text, encoding="utf-8")
    return path


# 1. Keep the passphrase out of git.

def test_features_yaml_is_git_ignored_and_example_is_shipped():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "features.yaml" in ignored
    assert EXAMPLE.is_file()


@pytest.mark.skipif(shutil.which("git") is None or not (ROOT / ".git").exists(),
                    reason="needs this repository's git checkout")
def test_features_yaml_is_untracked_and_its_copy_would_be_ignored():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                             check=True).stdout.splitlines()
    assert "features.example.yaml" in tracked and "features.yaml" not in tracked
    check = subprocess.run(["git", "check-ignore", "-q", "features.yaml"], cwd=ROOT)
    assert check.returncode == 0


def test_readme_tells_teams_to_copy_the_example():
    assert "cp features.example.yaml features.yaml" in (ROOT / "README.md").read_text(
        encoding="utf-8")


# 2. Reject duplicate keys.

@pytest.mark.parametrize(("text", "path"), [
    (f"version: 1\nversion: 1\ncards:\n{CARD_LINES}exam_vault:\n  passphrase: \"{SECRET}\"\n",
     "version"),
    (f"version: 1\ncards:\n{CARD_LINES}exam_vault:\n  passphrase: \"first-pass-1\"\n"
     f"  passphrase: \"{SECRET}\"\n", "exam_vault.passphrase"),
    (f"version: 1\ncards:\n{CARD_LINES}  student_memory: true\nexam_vault:\n"
     f"  passphrase: \"{SECRET}\"\n", "cards.student_memory"),
])
def test_duplicate_key_rejected_naming_its_path(tmp_path, capsys, text, path):
    with pytest.raises(FormatError, match=rf"^{path}: duplicate key$"):
        loads(text)
    assert main([str(_file(tmp_path, text))]) == 1
    err = capsys.readouterr().err
    assert f"{path}: duplicate key" in err
    assert SECRET not in err and "first-pass-1" not in err


# 3. Reject anchors and aliases; keep values out of messages.

@pytest.mark.parametrize("text", [
    f"version: 1\ncards: &c\n{CARD_LINES}exam_vault:\n  passphrase: \"{SECRET}\"\n",
    f"version: 1\ncards:\n{CARD_LINES}exam_vault:\n  passphrase: &p \"{SECRET}\"\n"
    "extra: *p\n",
    "a: &a [x, x]\nb: *a\n",
])
def test_anchors_and_aliases_rejected(text):
    with pytest.raises(FormatError, match="anchors and aliases"):
        loads(text)


def test_alias_bomb_rejected_fast_with_a_short_message(tmp_path, capsys):
    """Tuhin's case: aliases turned a 360-byte file into a 5.2 MB error line."""
    lines = ['a: &a ["xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"]']
    for i, name in enumerate("bcdefghij"):
        prev = "abcdefghij"[i]
        lines.append(f"{name}: &{name} [{', '.join(['*' + prev] * 10)}]")
    lines.append("version: *j")
    path = _file(tmp_path, "\n".join(lines) + "\n")
    start = time.monotonic()
    assert main([str(path)]) == 1
    assert time.monotonic() - start < 1.0
    err = capsys.readouterr().err
    assert "anchors and aliases" in err and len(err) < 300


def test_merge_key_rejected():
    with pytest.raises(FormatError, match=r"^exam_vault\.<<: merge keys"):
        loads(f"version: 1\ncards:\n{CARD_LINES}exam_vault:\n  <<: {{passphrase: x}}\n")


@pytest.mark.parametrize(("data", "value"), [
    ({"version": "1-secret-version"}, "1-secret-version"),
    ({"cards": {**{n: False for n in CARDS}, "notice_board_reader": "yes-please-secret"}},
     "yes-please-secret"),
    ({"cards": "card-secret-string"}, "card-secret-string"),
    ({"exam_vault": {"passphrase": 98765432}}, "98765432"),
    ({"exam_vault": {"passphrase": "pässphrase-secret"}}, "pässphrase-secret"),
    ({"exam_vault": {"passphrase": " padded-secret"}}, "padded-secret"),
    ({"exam_vault": "vault-secret-string"}, "vault-secret-string"),
])
def test_errors_show_key_path_and_type_never_the_value(data, value):
    full = {"version": 1, "cards": {n: False for n in CARDS},
            "exam_vault": {"passphrase": SECRET}, **data}
    errors = validate(full)
    assert errors
    assert all(value not in error for error in errors), errors
    assert all(":" in error for error in errors)  # every message starts with a key path


def test_type_is_named_in_the_message():
    errors = validate({"version": 1, "cards": {n: "yes" for n in CARDS},
                       "exam_vault": {"passphrase": 12345678}})
    assert "cards.timetable_lookup: must be true or false, not str" in errors
    assert "exam_vault.passphrase: must be a quoted string, not int" in errors


def test_parse_error_does_not_quote_the_offending_line(tmp_path, capsys):
    """PyYAML's own message quotes the line; the checker prints only line and column."""
    path = _file(tmp_path, f"version: 1\nexam_vault:\n  passphrase: {SECRET}: x\n")
    assert main([str(path)]) == 1
    err = capsys.readouterr().err
    assert "cannot parse: line 3" in err and SECRET not in err


# The placeholder: check_features.py fails on "change-me" (the builder refuses it too).

def test_placeholder_passphrase_fails_the_check(capsys):
    assert main([str(EXAMPLE)]) == 1
    err = capsys.readouterr().err
    assert 'exam_vault.passphrase: still the placeholder "change-me"' in err


def test_a_real_passphrase_passes(tmp_path):
    text = EXAMPLE.read_text(encoding="utf-8").replace('"change-me"', f'"{SECRET}"')
    assert main([str(_file(tmp_path, text))]) == 0


# Tags, construction errors and reader errors must not leak a value either.

SENTINEL = "PRIVATE_SENTINEL_77"


@pytest.mark.parametrize("text", [
    f"exam_vault:\n  passphrase: !!int {SENTINEL}\n",
    f"exam_vault:\n  passphrase: !{SENTINEL} x\n",
    f"exam_vault:\n  passphrase: !!binary {SENTINEL}\n",
    f"exam_vault:\n  passphrase: !!timestamp {SENTINEL}\n",
    f"? [{SENTINEL}, x]\n: 1\n",
    f"exam_vault:\n  passphrase: \"{SENTINEL}\\q\"\n",
    "[" * 2000 + SENTINEL,
])
def test_tags_and_unreadable_values_fail_without_echoing_them(tmp_path, capsys, text):
    assert main([str(_file(tmp_path, text))]) == 1
    captured = capsys.readouterr()
    assert SENTINEL not in captured.err and SENTINEL not in captured.out
    assert "Traceback" not in captured.err
    assert "cannot parse" in captured.err


def test_valid_explicit_tag_still_parses():
    """Tags are YAML that safe_load reads; the format (ADR 0007) does not forbid them."""
    assert loads("version: !!int 1\n") == {"version": 1}


def test_unreadable_character_fails_without_traceback(tmp_path, capsys):
    path = _file(tmp_path, "version: 1\n#\x00\n")
    assert main([str(path)]) == 1
    captured = capsys.readouterr()
    assert "cannot parse: not valid YAML" in captured.err and "Traceback" not in captured.err
