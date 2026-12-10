import copy
from pathlib import Path

import pytest
import yaml
from scripts.check_features import CARDS, claimed, load, main, validate

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "features.example.yaml"
OWN = "our-team-pass-77"


@pytest.fixture
def valid():
    return {
        "version": 1,
        "cards": {name: False for name in CARDS},
        "exam_vault": {"passphrase": OWN},
    }


def _own_copy(tmp_path, passphrase=OWN):
    """What a team does: cp features.example.yaml features.yaml, then set a passphrase."""
    text = EXAMPLE.read_text(encoding="utf-8").replace('"change-me"', f'"{passphrase}"')
    path = tmp_path / "features.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_example_file_parses_with_plain_safe_load_and_holds_the_placeholder():
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    assert data == {
        "version": 1,
        "cards": {name: False for name in CARDS},
        "exam_vault": {"passphrase": "change-me"},
    }
    assert load(EXAMPLE) == data


def test_cli_accepts_a_copy_with_the_teams_own_passphrase(tmp_path, capsys):
    assert main([str(_own_copy(tmp_path))]) == 0
    assert "claims 0 card(s)" in capsys.readouterr().out


def test_cli_rejects_invalid_file(tmp_path, capsys):
    bad = tmp_path / "features.yaml"
    bad.write_text("version: 2\ncards: {}\nexam_vault: {passphrase: short}\n", encoding="utf-8")
    assert main([str(bad)]) == 1
    err = capsys.readouterr().err
    assert "version" in err and "cards.timetable_lookup" in err and "exam_vault.passphrase" in err


def test_cli_rejects_unparseable_yaml(tmp_path):
    bad = tmp_path / "features.yaml"
    bad.write_text("cards: [unclosed\n", encoding="utf-8")
    assert main([str(bad)]) == 1


def test_claimed_cards_follow_card_order(valid):
    valid["cards"]["student_memory"] = True
    valid["cards"]["timetable_lookup"] = True
    assert validate(valid) == []
    assert claimed(valid) == ["timetable_lookup", "student_memory"]


def _errors_after(valid, change):
    data = copy.deepcopy(valid)
    change(data)
    return validate(data)


@pytest.mark.parametrize(
    ("change", "names"),
    [
        (lambda d: d["cards"].pop("leave_request_tool"), "cards.leave_request_tool"),
        (lambda d: d["cards"].update(weather_bot=True), "cards.weather_bot"),
        (lambda d: d["cards"].update(notice_board_reader="yes please"),
         "cards.notice_board_reader"),
        (lambda d: d["cards"].update(email_draft_tool=1), "cards.email_draft_tool"),
        (lambda d: d.update(cards=["timetable_lookup"]), "cards"),
        (lambda d: d["exam_vault"].pop("passphrase"), "exam_vault.passphrase"),
        (lambda d: d["exam_vault"].update(passphrase="short"), "exam_vault.passphrase"),
        (lambda d: d["exam_vault"].update(passphrase="x" * 65), "exam_vault.passphrase"),
        (lambda d: d["exam_vault"].update(passphrase=12345678), "exam_vault.passphrase"),
        (lambda d: d["exam_vault"].update(passphrase=" padded-pass"), "exam_vault.passphrase"),
        (lambda d: d["exam_vault"].update(passphrase="pässphrase"), "exam_vault.passphrase"),
        (lambda d: d["exam_vault"].update(hint="x"), "exam_vault.hint"),
        (lambda d: d.update(exam_vault="change-me"), "exam_vault"),
        (lambda d: d.update(version=2), "version"),
        (lambda d: d.update(version="1"), "version"),
        (lambda d: d.update(version=True), "version"),
        (lambda d: d.pop("version"), "version"),
        (lambda d: d.pop("cards"), "cards"),
        (lambda d: d.pop("exam_vault"), "exam_vault"),
        (lambda d: d.update(team="red"), "team"),
    ],
    ids=[
        "missing-card", "unknown-card", "string-claim", "int-claim", "cards-not-mapping",
        "missing-passphrase", "short-passphrase", "long-passphrase", "int-passphrase",
        "padded-passphrase", "non-ascii-passphrase", "extra-vault-key", "vault-not-mapping",
        "wrong-version", "string-version", "bool-version", "missing-version",
        "missing-cards", "missing-vault", "extra-top-level-key",
    ],
)
def test_each_violation_names_its_key(valid, change, names):
    errors = _errors_after(valid, change)
    assert errors, "the change should make the file invalid"
    assert any(error.startswith(f"{names}:") for error in errors), errors


@pytest.mark.parametrize("data", [None, [], "version: 1"])
def test_non_mapping_document_fails(data):
    assert validate(data) != []


def test_unquoted_numeric_passphrase_in_yaml_is_rejected():
    data = yaml.safe_load(
        "version: 1\ncards:\n" + "".join(f"  {name}: false\n" for name in CARDS)
        + "exam_vault:\n  passphrase: 12345678\n"
    )
    assert validate(data) == ["exam_vault.passphrase: must be a quoted string, not int"]


def test_load_reads_example_file():
    assert load(EXAMPLE)["version"] == 1
