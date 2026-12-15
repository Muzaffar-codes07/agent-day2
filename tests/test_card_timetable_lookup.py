from tools.timetable_lookup import DECLARATION, run


def test_declaration_name():
    assert DECLARATION["name"] == "timetable_lookup"


def test_cse_b_monday_first_class():
    result = run({"section": "CSE-B", "day": "Monday"})
    assert result["section"] == "CSE-B"
    assert result["day"] == "monday"
    assert result["classes"][0]["subject"] == "Operating Systems"
    assert {"time", "subject", "room"} <= set(result["classes"][0].keys())


def test_normalizes_whitespace_and_case():
    result = run({"section": " cse-b ", "day": " MONDAY "})
    assert "error" not in result
    assert result["classes"][0]["subject"] == "Operating Systems"


def test_unknown_section_or_day_returns_error():
    assert "error" in run({"section": "UNKNOWN-Z", "day": "Monday"})
    assert "error" in run({"section": "CSE-B", "day": "Sunday"})
    assert "error" in run({"section": "_note", "day": "monday"})


def test_empty_or_invalid_args_returns_error():
    assert "error" in run({})
    assert "error" in run({"section": "CSE-B"})
    assert "error" in run({"day": "Monday"})
    assert "error" in run(None)
