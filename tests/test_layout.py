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
