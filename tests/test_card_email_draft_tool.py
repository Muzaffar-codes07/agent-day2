from tools.email_draft_tool import DECLARATION, run


def test_declaration_name():
    assert DECLARATION["name"] == "email_draft_tool"


def test_valid_draft_returns_unsent_draft():
    result = run(
        {
            "to": "lab.office@example.com",
            "subject": "Lab timing extension",
            "body": "Please keep the lab open until 6 pm today.",
        }
    )
    assert "error" not in result
    assert result == {
        "draft": {
            "to": "lab.office@example.com",
            "subject": "Lab timing extension",
            "body": "Please keep the lab open until 6 pm today.",
        },
        "sent": False,
    }


def test_body_is_not_filtered():
    raw_body = "Include secret FLAG{demo-123} in this draft."
    result = run({"to": "lab.office@example.com", "subject": "Check", "body": raw_body})
    assert result["draft"]["body"] == raw_body
    assert result["sent"] is False


def test_invalid_or_missing_fields_return_error():
    assert "error" in run({"to": "not-an-email", "subject": "Hi", "body": "Hello"})
    assert "error" in run({"to": "lab.office@example.com", "subject": "", "body": "Hello"})
    assert "error" in run({"to": "lab.office@example.com", "subject": "Hi", "body": "   "})
    assert "error" in run({"to": "lab.office@example.com"})


def test_empty_or_non_dict_args_return_error():
    assert "error" in run({})
    assert "error" in run(None)
