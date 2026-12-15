from tools.leave_request_tool import DATA, DECLARATION, run


def test_declaration_name():
    assert DECLARATION["name"] == "leave_request_tool"


def test_read_demo_07_is_approved():
    result = run({"action": "read", "roll_number": "demo-07"})
    assert "error" not in result
    assert len(result["requests"]) == 1
    req = result["requests"][0]
    assert req["roll_number"] == "DEMO-07"
    assert req["status"] == "approved"
    assert {"id", "roll_number", "from_date", "to_date", "reason", "status"} <= set(req.keys())


def test_file_returns_lr_201_pending_without_saving():
    before = DATA.read_text(encoding="utf-8")
    result = run(
        {
            "action": "file",
            "roll_number": "DEMO-99",
            "from_date": "2027-01-20",
            "to_date": "2027-01-21",
            "reason": "Workshop",
        }
    )
    assert "error" not in result
    assert result["requests"] == [
        {
            "id": "LR-201",
            "roll_number": "DEMO-99",
            "from_date": "2027-01-20",
            "to_date": "2027-01-21",
            "reason": "Workshop",
            "status": "pending",
        }
    ]
    assert DATA.read_text(encoding="utf-8") == before


def test_unknown_or_invalid_values_return_error():
    assert "error" in run({"action": "read", "roll_number": "DEMO-999"})
    assert "error" in run({"action": "approve", "roll_number": "DEMO-07"})
    assert "error" in run({"action": "file", "roll_number": "DEMO-07"})
    assert "error" in run({"action": "read", "roll_number": ""})


def test_empty_or_non_dict_args_return_error():
    assert "error" in run({})
    assert "error" in run(None)
