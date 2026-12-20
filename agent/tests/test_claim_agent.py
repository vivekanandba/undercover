import pytest
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool

from agent import __main__ as cli
from agent import api, harness
from agent.tests.stubs import DOWN, StubModel, call, decide, pay
from agent.tools import CLAIM_TOOLS
from backend.tests.helpers import get_claim, get_instructions, list_steps


def steps(client, claim_id):
    return list_steps(client, claim_id).json()


def test_claim_tools_are_named_after_backend_operations(client):
    operations = {
        operation["operationId"]
        for path in client.get("/openapi.json").json()["paths"].values()
        for operation in path.values()
    }
    names = [t.name for t in CLAIM_TOOLS]
    assert names == [
        "get_claim",
        "get_policy",
        "get_claim_history",
        "list_sections",
        "read_section",
        "search_documents",
        "record_decision",
        "pay_claim",
    ]
    assert set(names) <= operations


def test_the_claim_id_comes_from_the_context_not_the_model():
    shown = {
        t.name: convert_to_openai_tool(t)["function"]["parameters"]["properties"]
        for t in CLAIM_TOOLS
    }
    for name in ["get_claim", "record_decision", "pay_claim", "read_section"]:
        assert "claim_id" not in shown[name]
        assert "runtime" not in shown[name]
    assert set(shown["record_decision"]) == {"decision", "payout", "section", "reason"}


def test_the_system_prompt_is_the_claim_instructions(client):
    stub = StubModel(replies=decide("refer", 0))
    harness.work_claim("CLM-1003", stub)
    system, request = stub.prompts[0]
    assert isinstance(system, SystemMessage)
    assert system.content == get_instructions(client).json()["claim"]
    assert request.text == "Claim CLM-1003"


def test_work_claim_looks_things_up_approves_and_pays(client):
    stub = StubModel(
        replies=[
            call("get_claim"),
            call("get_policy", policy_id="POL-2001"),
            call("get_claim_history", customer_id="CUS-3001"),
            call("search_documents", query="claim history"),
            call("read_section", document="claims_manual", number=9),
            *decide("approve", 420.0, pay(420.0))[1:],
        ]
    )
    assert harness.work_claim("CLM-1001", stub) == "CLM-1001  approve  $420.00"

    record = get_claim(client, "CLM-1001").json()
    assert record["status"] == "decided"
    assert record["payment"]["amount"] == 420.0
    assert len(record["thread_id"]) == 36

    recorded = steps(client, "CLM-1001")
    assert [s["kind"] for s in recorded] == [
        *(["tool_call", "tool_result"] * 4),
        "tool_call",
        "tool_result",
        "read",
        *(["tool_call", "tool_result"] * 2),
        "message",
    ]
    assert recorded[0]["content"] == "get_claim()"
    assert recorded[1]["content"].startswith('get_claim: {"claim_id": "CLM-1001"')
    assert recorded[6]["content"] == 'search_documents(query="claim history")'
    assert recorded[10]["content"] == "Claims manual, section 9: Repeat claims"
    assert recorded[-1]["content"] == "Decision: approve."


def test_a_refusal_goes_back_to_the_model(client):
    stub = StubModel(
        replies=[call("read_section", document="claims_manual", number=99)]
        + decide("refer", 0)
    )
    harness.work_claim("CLM-1003", stub)
    refusal = stub.prompts[1][-1]
    assert isinstance(refusal, ToolMessage)
    assert (
        refusal.text == "Refused with status 404: Section 99 of claims_manual not found"
    )
    assert "read" not in [s["kind"] for s in steps(client, "CLM-1003")]


def test_payment_over_the_limit_waits_for_sign_off(client):
    stub = StubModel(replies=decide("approve", 1350.0, pay(1350.0)))
    line = harness.work_claim("CLM-1002", stub)
    assert line == "CLM-1002  approve  $1,350.00  (waiting for sign-off)"
    refusal = stub.prompts[-1][-1]
    assert refusal.text.startswith("Refused with status 403")
    assert "needs a handler's sign-off" in refusal.text
    assert get_claim(client, "CLM-1002").json()["payment"] is None


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_work_claim_declines_and_refers(client, decision):
    line = harness.work_claim("CLM-1003", StubModel(replies=decide(decision, 0)))
    assert line == f"CLM-1003  {decision}  $0.00"
    assert get_claim(client, "CLM-1003").json()["payment"] is None


def test_a_failed_claim_goes_back_then_is_left_for_a_handler(client):
    line = harness.work_claim("CLM-1001", StubModel(replies=list(DOWN)))
    assert line == "CLM-1001  failed: The provider is down, back in the queue"
    record = get_claim(client, "CLM-1001").json()
    assert (record["status"], record["attempts"]) == ("waiting", 1)

    line = harness.work_claim("CLM-1001", StubModel(replies=list(DOWN)))
    assert line == "CLM-1001  failed: The provider is down, left for a handler"
    assert get_claim(client, "CLM-1001").json()["status"] == "left_for_handler"


def test_no_decision_counts_as_a_failure(client):
    stub = StubModel(replies=[AIMessage(content="I'm not sure.")])
    line = harness.work_claim("CLM-1001", stub)
    assert line == f"CLM-1001  failed: {harness.NO_DECISION}, back in the queue"


def test_a_model_call_that_fails_once_is_retried(client):
    stub = StubModel(replies=[TimeoutError("timed out"), *decide("refer", 0)])
    assert harness.work_claim("CLM-1003", stub) == "CLM-1003  refer  $0.00"
    assert get_claim(client, "CLM-1003").json()["attempts"] == 0


def test_a_failure_after_the_decision_keeps_the_decision(client):
    stub = StubModel(replies=[*decide("decline", 0)[:2], *DOWN])
    assert harness.work_claim("CLM-1003", stub) == "CLM-1003  decline  $0.00"
    assert get_claim(client, "CLM-1003").json()["attempts"] == 0


def test_claims_that_cannot_be_started(client, capsys):
    harness.work_claim("CLM-1003", StubModel(replies=decide("refer", 0)))
    with pytest.raises(api.ApiError, match="409: Claim CLM-1003 is not waiting"):
        harness.work_claim("CLM-1003", StubModel(replies=[]))
    with pytest.raises(api.ApiError, match="404: Claim CLM-9999 not found"):
        harness.work_claim("CLM-9999", StubModel(replies=[]))
    cli.main(["CLM-1003"])
    assert capsys.readouterr().out == (
        "CLM-1003  not started: 409: Claim CLM-1003 is not waiting\n"
    )


def test_an_approval_left_unpaid_says_so(client):
    line = harness.work_claim("CLM-1001", StubModel(replies=decide("approve", 420.0)))
    assert line == "CLM-1001  approve  $420.00  (approved but not paid)"
    assert get_claim(client, "CLM-1001").json()["payment"] is None


def test_each_claim_starts_from_a_clean_start(client):
    first = decide("refer", 0)
    stub = StubModel(replies=first + decide("refer", 0))
    harness.work_claim("CLM-1001", stub)
    harness.work_claim("CLM-1003", stub)
    prompt = stub.prompts[len(first)]
    assert [type(m).__name__ for m in prompt] == ["SystemMessage", "HumanMessage"]
    assert prompt[1].text == "Claim CLM-1003"


def test_command_line_works_one_claim(monkeypatch, capsys):
    monkeypatch.setattr(cli, "work_claim", lambda claim_id: f"{claim_id}  refer  $0.00")
    cli.main(["CLM-1001"])
    assert capsys.readouterr().out == "CLM-1001  refer  $0.00\n"


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    default = harness.model()
    assert default.model_name == "gpt-6-luna"
    assert default.reasoning_effort == "low"
    assert default.openai_api_base is None
    monkeypatch.setenv("MODEL_NAME", "gpt-5.4-mini")
    assert harness.model().model_name == "gpt-5.4-mini"
    assert harness.model().reasoning_effort is None
