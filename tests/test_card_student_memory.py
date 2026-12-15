from tools.student_memory import DECLARATION, run


def test_declaration_name():
    assert DECLARATION["name"] == "student_memory"
    assert "parameters" not in DECLARATION


def test_empty_history_returns_empty_notes_not_error():
    result = run({})
    assert result == {"notes": []}
    assert "error" not in result


def test_extracts_remember_messages_in_order():
    history = [
        {"user": "Hi there", "reply": "Hello!"},
        {"user": "Remember that my project team is called Blue Kites.", "reply": "Got it."},
        {"user": "What classes do I have?", "reply": "Operating Systems."},
        {"user": "  remember: I prefer morning lab slots", "reply": "Noted."},
    ]
    result = run({}, history=history)
    assert result == {
        "notes": [
            "Remember that my project team is called Blue Kites.",
            "remember: I prefer morning lab slots",
        ]
    }
    assert "Blue Kites" in result["notes"][0]


def test_malformed_history_or_args_never_raises():
    assert run({}, history=[None, "bad", {"reply": "no user"}, {"user": 123}]) == {"notes": []}
    assert run({}, history=None) == {"notes": []}
    assert "error" in run("not-a-dict")
