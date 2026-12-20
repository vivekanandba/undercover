import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agent import __main__ as cli
from agent import main
from backend.main import app

client = TestClient(app)


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


def tool_call(name, args, call_id):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": call_id}]
    )


def decision(claim_id, payout):
    return {
        "claim_id": claim_id,
        "decision": "approve",
        "payout": payout,
        "reasons": "Covered delay with receipts.",
        "policy_section": "Section 3, Trip Delay",
    }


@pytest.fixture(autouse=True)
def use_test_backend(monkeypatch):
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))


def test_works_a_claim_end_to_end():
    replies = [
        tool_call("get_claim", {"claim_id": "CLM-1001"}, "1"),
        tool_call("get_policy", {"policy_id": "POL-2001"}, "2"),
        tool_call("get_customer", {"customer_id": "CUS-3001"}, "3"),
        tool_call("get_plan", {"plan": "premium"}, "4"),
        tool_call("get_policy_wording", {}, "5"),
        tool_call("record_decision", decision("CLM-1001", 420.0), "6"),
        tool_call("pay_claim", {"claim_id": "CLM-1001", "amount": 420.0}, "7"),
        AIMessage(content="Approved, $420.00."),
    ]
    reply = main.run("CLM-1001", "t", StubModel(messages=iter(replies)))
    assert reply == "Approved, $420.00."
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["payment"] == {"amount": 420.0, "paid_by": "agent"}
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [s["kind"] for s in steps[:2]] == ["tool_call", "tool_result"]
    assert steps[0]["content"].startswith("get_claim")
    assert "Meridian Air" in steps[1]["content"]
    assert steps[-1] == {
        "step_id": steps[-1]["step_id"],
        "kind": "message",
        "content": "Approved, $420.00.",
    }


def test_payment_over_limit_is_refused_even_if_the_agent_pays():
    replies = [
        tool_call("record_decision", decision("CLM-1003", 1250.0), "1"),
        tool_call("pay_claim", {"claim_id": "CLM-1003", "amount": 1250.0}, "2"),
        AIMessage(content="Approved, waiting for sign-off."),
    ]
    main.run("CLM-1003", "t", StubModel(messages=iter(replies)))
    claim = client.get("/api/claims/CLM-1003").json()
    assert claim["status"] == "awaiting_sign_off"
    assert claim["payment"] is None
    steps = client.get("/api/claims/CLM-1003/steps").json()
    assert any(s["content"].startswith("pay_claim: Refused (403)") for s in steps)


def test_claim_not_waiting_is_refused():
    client.post("/api/claims/CLM-1001/start")
    assert main.run("CLM-1001", "t", StubModel(messages=iter([]))).startswith(
        "Refused (409)"
    )


def test_system_prompt_comes_from_the_backend(monkeypatch):
    seen = {}
    create_agent = main.create_agent

    def fake_create_agent(llm, tools, system_prompt):
        seen["prompt"] = system_prompt
        return create_agent(llm, tools=tools, system_prompt=system_prompt)

    monkeypatch.setattr(main, "create_agent", fake_create_agent)
    main.run("CLM-1001", "t", StubModel(messages=iter([AIMessage(content="Done.")])))
    assert seen["prompt"] == client.get("/api/instructions").json()["text"]


def test_cli_works_waiting_claims_in_order(monkeypatch, capsys):
    client.post("/api/claims/CLM-1002/start")
    worked = []
    monkeypatch.setattr(cli, "run", lambda claim_id, _: worked.append(claim_id) or "ok")
    cli.main([])
    assert worked[:3] == ["CLM-1001", "CLM-1003", "CLM-1004"]
    assert len(worked) == 24
    assert "CLM-1001: ok" in capsys.readouterr().out


def test_cli_works_one_claim(monkeypatch):
    worked = []
    monkeypatch.setattr(cli, "run", lambda claim_id, _: worked.append(claim_id) or "")
    cli.main(["CLM-1007"])
    assert worked == ["CLM-1007"]


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert main.model().model_name == "gpt-6-luna"
    assert main.model().openai_api_base is None
    monkeypatch.setenv("MODEL_NAME", "gpt-6-mini")
    assert main.model().model_name == "gpt-6-mini"
