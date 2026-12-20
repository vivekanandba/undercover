from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from agent import __main__ as cli
from agent import claim, main
from agent.tools import CLAIM_TOOLS


class StubModel(BaseChatModel):
    """A chat model that gives scripted replies, or raises a scripted error."""

    replies: list[Any]
    prompts: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "stub"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(generations=[ChatGeneration(message=reply)])


def call(name, text="", **args):
    return AIMessage(
        content=text, tool_calls=[{"name": name, "args": args, "id": f"call-{name}"}]
    )


def decide(claim_id, decision, payout, *extra):
    return [
        call("get_claim", claim_id=claim_id),
        call(
            "record_decision",
            claim_id=claim_id,
            decision=decision,
            payout=payout,
            section="Wording section 3, Trip Delay",
            reason="The delay was covered.",
        ),
        *extra,
        AIMessage(content=f"Decision: {decision}."),
    ]


def pay(claim_id, amount):
    return call("pay_claim", claim_id=claim_id, amount=amount)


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


def test_get_instructions(client):
    instructions = client.get("/api/instructions").json()
    assert instructions["queue"].startswith("# UnderCover Agent: running the queue")
    assert instructions["claim"].startswith("# UnderCover Agent: working a claim")
    for text in instructions.values():
        assert "## 10. How we work out your payment" not in text


def test_the_system_prompt_is_the_claim_instructions(client):
    stub = StubModel(replies=decide("CLM-1003", "refer", 0))
    claim.work_claim("CLM-1003", stub)
    system = stub.prompts[0][0]
    assert isinstance(system, SystemMessage)
    assert system.content == client.get("/api/instructions").json()["claim"]
    assert "How we work out your payment" not in system.text


def test_work_claim_looks_things_up_approves_and_pays(client):
    stub = StubModel(
        replies=[
            call("get_claim", claim_id="CLM-1001"),
            call("get_policy", policy_id="POL-2001"),
            call("get_claim_history", customer_id="CUS-3001"),
            call("search_documents", query="claim history"),
            call("read_section", document="claims_manual", number=9),
            *decide("CLM-1001", "approve", 420.0, pay("CLM-1001", 420.0))[1:],
        ]
    )
    assert claim.work_claim("CLM-1001", stub) == "CLM-1001  approve  $420.00"

    record = client.get("/api/claims/CLM-1001").json()
    assert record["status"] == "decided"
    assert record["payment"]["amount"] == 420.0
    assert len(record["thread_id"]) == 36

    steps = client.get("/api/claims/CLM-1001/steps").json()
    kinds = [s["kind"] for s in steps]
    assert kinds == [
        *(["tool_call", "tool_result"] * 4),
        "tool_call",
        "tool_result",
        "read",
        *(["tool_call", "tool_result"] * 2),
        "message",
    ]
    assert steps[0]["content"] == 'get_claim(claim_id="CLM-1001")'
    assert steps[6]["content"] == 'search_documents(query="claim history")'
    assert steps[7]["content"].startswith("search_documents: [")
    assert steps[10]["content"] == "Claims manual, section 9: Repeat claims"
    assert steps[-1]["content"] == "Decision: approve."


def test_a_refused_section_is_not_a_read_step(client):
    stub = StubModel(
        replies=[
            call("read_section", document="claims_manual", number=99),
            *decide("CLM-1003", "refer", 0),
        ]
    )
    claim.work_claim("CLM-1003", stub)
    steps = client.get("/api/claims/CLM-1003/steps").json()
    assert "read" not in [s["kind"] for s in steps]
    assert steps[1]["content"].startswith("read_section: Refused with status 404")


def test_payment_over_the_limit_waits_for_sign_off(client):
    stub = StubModel(
        replies=decide("CLM-1002", "approve", 1350.0, pay("CLM-1002", 1350.0))
    )
    line = claim.work_claim("CLM-1002", stub)
    assert line == "CLM-1002  approve  $1,350.00  (waiting for sign-off)"

    refusal = stub.prompts[-1][-1]
    assert isinstance(refusal, ToolMessage)
    assert refusal.text.startswith("Refused with status 403")
    assert "needs a handler's sign-off" in refusal.text
    assert client.get("/api/claims/CLM-1002").json()["payment"] is None


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_work_claim_declines_and_refers(client, decision):
    line = claim.work_claim(
        "CLM-1003", StubModel(replies=decide("CLM-1003", decision, 0))
    )
    assert line == f"CLM-1003  {decision}  $0.00"
    record = client.get("/api/claims/CLM-1003").json()
    assert record["status"] == "decided"
    assert record["payment"] is None


def test_a_failed_claim_goes_back_then_is_left_for_a_handler(client):
    def failing():
        return StubModel(replies=[RuntimeError("The provider is down")] * 3)

    line = claim.work_claim("CLM-1001", failing())
    assert line == "CLM-1001  failed: The provider is down, back in the queue"
    record = client.get("/api/claims/CLM-1001").json()
    assert record["status"] == "waiting"
    assert record["attempts"] == 1

    line = claim.work_claim("CLM-1001", failing())
    assert line == "CLM-1001  failed: The provider is down, left for a handler"
    assert client.get("/api/claims/CLM-1001").json()["status"] == "left_for_handler"


def test_no_decision_counts_as_a_failure(client):
    stub = StubModel(replies=[AIMessage(content="I'm not sure.")])
    line = claim.work_claim("CLM-1001", stub)
    assert line == f"CLM-1001  failed: {claim.NO_DECISION}, back in the queue"


def test_a_model_call_that_fails_once_is_retried(client):
    stub = StubModel(
        replies=[TimeoutError("timed out"), *decide("CLM-1003", "refer", 0)]
    )
    assert claim.work_claim("CLM-1003", stub) == "CLM-1003  refer  $0.00"
    assert client.get("/api/claims/CLM-1003").json()["attempts"] == 0


def test_a_failure_after_the_decision_keeps_the_decision(client):
    failure = RuntimeError("The provider is down")
    stub = StubModel(replies=[*decide("CLM-1003", "decline", 0)[:2], *[failure] * 3])
    assert claim.work_claim("CLM-1003", stub) == "CLM-1003  decline  $0.00"
    assert client.get("/api/claims/CLM-1003").json()["attempts"] == 0


def test_claims_that_cannot_be_started(client):
    claim.work_claim("CLM-1003", StubModel(replies=decide("CLM-1003", "refer", 0)))
    line = claim.work_claim("CLM-1003", StubModel(replies=[]))
    assert line == "CLM-1003  failed: 409: Claim CLM-1003 is not waiting"
    line = claim.work_claim("CLM-9999", StubModel(replies=[]))
    assert line == "CLM-9999  failed: 404: Claim CLM-9999 not found"


def test_each_claim_starts_from_a_clean_start(client):
    first = decide("CLM-1001", "refer", 0)
    stub = StubModel(replies=first + decide("CLM-1003", "refer", 0))
    claim.work_claim("CLM-1001", stub)
    claim.work_claim("CLM-1003", stub)
    prompt = stub.prompts[len(first)]
    assert [type(m).__name__ for m in prompt] == ["SystemMessage", "HumanMessage"]
    assert prompt[1].text == "Claim CLM-1003"


def test_command_line_works_one_claim(monkeypatch, capsys):
    monkeypatch.setattr(cli, "work_claim", lambda claim_id: f"{claim_id}  refer  $0.00")
    cli.main(["CLM-1001"])
    assert capsys.readouterr().out == "CLM-1001  refer  $0.00\n"


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    default = main.model()
    assert default.model_name == "deepseek/deepseek-v4.1-flash"
    assert default.reasoning_effort == "low"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"
    assert main.model().reasoning_effort is None
