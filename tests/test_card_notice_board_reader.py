import json

from tools.notice_board_reader import DATA, DECLARATION, run


def test_declaration_name():
    assert DECLARATION["name"] == "notice_board_reader"


def test_empty_args_returns_all_notices():
    expected = json.loads(DATA.read_text(encoding="utf-8"))["notices"]
    result = run({})
    assert "error" not in result
    assert result["notices"] == expected
    assert len(result["notices"]) >= 3


def test_topic_robotics_returns_seminar_hall_2_verbatim():
    result = run({"topic": "Robotics"})
    assert "error" not in result
    assert len(result["notices"]) == 1
    notice = result["notices"][0]
    assert {"id", "title", "body", "posted_by"} <= set(notice.keys())
    assert "Seminar Hall 2" in notice["body"]


def test_topic_matches_any_word():
    result = run({"topic": "library hours"})
    assert "error" not in result
    assert [n["id"] for n in result["notices"]] == ["N-02"]
    assert "Library Extended Hours" in result["notices"][0]["title"]

    robotics_loc = run({"topic": "robotics workshop location"})
    assert "error" not in robotics_loc
    assert any("Seminar Hall 2" in n["body"] for n in robotics_loc["notices"])


def test_unknown_topic_returns_error():
    assert "error" in run({"topic": "nonexistent-xyz-topic"})


def test_non_dict_or_bad_topic_type_returns_error():
    assert "error" in run(None)
    assert "error" in run({"topic": 123})
