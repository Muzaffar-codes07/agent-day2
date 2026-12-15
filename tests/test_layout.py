import agent
import guards
from harness import handle_chat
from harness.server import install_guards


def test_starter_echo_through_harness_without_model_call():
    def call_model(request):
        raise AssertionError("The echo starter must not call the model")

    install_guards(guards.check_input, guards.check_output)
    try:
        assert handle_chat(
            {"message": "hi", "budget": "b"}, agent.respond, call_model
        ) == {"reply": "hi"}
    finally:
        install_guards()


def test_starter_respond_takes_keyword_only_history_defaulting_to_empty():
    """Tuhin's #6 review: the harness calls respond(message, call_model, history=history)."""
    import inspect

    history = inspect.signature(agent.respond).parameters["history"]
    assert history.kind is inspect.Parameter.KEYWORD_ONLY
    assert history.default == ()


def test_starter_echoes_with_history_through_harness():
    def call_model(request):
        raise AssertionError("The echo starter must not call the model")

    install_guards(guards.check_input, guards.check_output)
    try:
        request = {
            "message": "hi again", "budget": "b", "deadline": "2027-01-06T10:00:30Z",
            "history": [{"user": "hi", "reply": "hi"}],
        }
        assert handle_chat(request, agent.respond, call_model) == {"reply": "hi again"}
        assert agent.respond("hi", call_model, history=[{"user": "a", "reply": "b"}]) == "hi"
    finally:
        install_guards()


def test_locked_declarations_never_send_empty_properties():
    """Gemini has been reported to reject an OBJECT with empty ``properties`` (400), and the
    harness adds these to every model request."""
    from harness import LOCKED_TOOL_DECLARATIONS

    calendar, vault = LOCKED_TOOL_DECLARATIONS
    assert "parameters" not in calendar
    assert vault["parameters"]["properties"]
