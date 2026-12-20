"""The claim agent: works one claim from a clean start and reports in one line."""

import uuid

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.memory import InMemorySaver

from agent.main import call_backend, middleware, model, steps
from agent.tools import CLAIM_TOOLS, request

CALL_LIMIT = 30
NO_DECISION = "The agent finished without recording a decision"


def run(claim_id: str, thread_id: str, llm: BaseChatModel) -> str:
    """Work one claim with a fresh agent, recording each step, and return the reply."""
    call_backend("POST", f"/api/claims/{claim_id}/start", {"thread_id": thread_id})
    instructions = call_backend("GET", "/api/instructions")["claim"]
    agent = create_agent(
        llm,
        tools=CLAIM_TOOLS,
        system_prompt=instructions,
        middleware=middleware(CALL_LIMIT),
        checkpointer=InMemorySaver(),
    )
    states = agent.stream(
        {"messages": [{"role": "user", "content": f"Claim {claim_id}"}]},
        config={"configurable": {"thread_id": thread_id}},
        stream_mode="values",
    )
    messages = next(states)["messages"]
    for state in states:
        for message in state["messages"][len(messages) :]:
            for kind, content in steps(message):
                call_backend(
                    "POST",
                    f"/api/claims/{claim_id}/steps",
                    {"kind": kind, "content": content},
                )
        messages = state["messages"]
    return messages[-1].text


def outcome(claim: dict) -> str:
    """One line for a decided claim, like CLM-1001  approve  $420.00."""
    decision = claim["decision"]
    line = f"{claim['claim_id']}  {decision['decision']}  ${decision['payout']:,.2f}"
    if claim["status"] == "waiting_for_sign_off":
        line += "  (waiting for sign-off)"
    return line


def work_claim(claim_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim and report in one line; a failed claim is released, not raised."""
    thread_id = str(uuid.uuid4())
    problem = None
    try:
        run(claim_id, thread_id, llm or model())
    except Exception as error:  # one failed claim must never stop the queue
        problem = str(error) or type(error).__name__
    response = request("GET", f"/api/claims/{claim_id}")
    if response.is_error or response.json()["thread_id"] != thread_id:
        return f"{claim_id}  failed: {problem}"
    claim = response.json()
    if claim["decision"] is not None:
        return outcome(claim)
    reason = problem or NO_DECISION
    released = call_backend(
        "POST", f"/api/claims/{claim_id}/release", {"reason": reason}
    )
    if released["status"] == "left_for_handler":
        return f"{claim_id}  failed: {reason}, left for a handler"
    return f"{claim_id}  failed: {reason}, back in the queue"
