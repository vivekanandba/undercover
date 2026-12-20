"""The queue agent: plans a run as a to-do list and hands each claim on."""

import json
import uuid
from typing import Any, Literal, TypedDict

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.memory import InMemorySaver

from agent import claim
from agent.main import call_backend, middleware, model
from agent.tools import reply, request

CALL_LIMIT = 200
NUDGES = 2


class Todo(TypedDict):
    claim_id: str
    content: str
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


def waiting() -> list[dict[str, Any]]:
    """The claims waiting in the queue, in id order."""
    fields = ["claim_id", "claim_type", "summary", "amount_claimed"]
    return [
        {field: c[field] for field in fields}
        for c in call_backend("GET", "/api/claims")
        if c["status"] == "waiting"
    ]


def queue_tools(
    run_id: int, cap: int, llm: BaseChatModel, started: set[str]
) -> list[BaseTool]:
    """The queue agent's tools, bound to one run."""

    @tool
    def list_claims() -> str:
        """List the claims waiting in the queue: id, type, summary and amount."""
        return json.dumps(waiting())

    @tool
    def write_todos(todos: list[Todo]) -> str:
        """Replace the run's to-do list. Send every item with its current status."""
        return reply(request("PUT", f"/api/runs/{run_id}/todos", {"todos": todos}))

    @tool
    def work_claim(claim_id: str) -> str:
        """Hand a waiting claim to a fresh claim handler, which replies in one line."""
        if claim_id not in started and len(started) >= cap:
            return f"Refused: this run is capped at {cap} claims"
        if claim_id not in {c["claim_id"] for c in waiting()}:
            return f"Refused: {claim_id} is not waiting in the queue"
        started.add(claim_id)
        line = claim.work_claim(claim_id, llm)
        print(line, flush=True)
        return line

    return [list_claims, write_todos, work_claim]


def missed(cap: int, started: set[str]) -> list[str]:
    """Waiting claims the run could still work within its cap."""
    room = cap - len(started)
    return [c["claim_id"] for c in waiting()][: max(room, 0)]


def work_queue(cap: int | None = None, llm: BaseChatModel | None = None) -> str:
    """Run the queue agent on up to cap waiting claims and return its summary."""
    llm = llm or model()
    cap = cap or max(len(waiting()), 1)
    run_id = call_backend("POST", "/api/runs", {"cap": cap})["run_id"]
    started: set[str] = set()
    agent = create_agent(
        llm,
        tools=queue_tools(run_id, cap, llm, started),
        system_prompt=call_backend("GET", "/api/instructions")["queue"],
        middleware=middleware(CALL_LIMIT),
        checkpointer=InMemorySaver(),
    )
    config: RunnableConfig = {"configurable": {"thread_id": str(uuid.uuid4())}}
    message = f"Please work the queue. This run may work at most {cap} claims."
    summary = "The run finished with no summary."
    try:
        for _ in range(NUDGES + 1):
            state = agent.invoke({"messages": [HumanMessage(message)]}, config)
            summary = state["messages"][-1].text or summary
            left = missed(cap, started)
            if not left:
                break
            message = (
                f"These claims are still waiting and within the cap: {', '.join(left)}."
                " Work them, then finish with your summary."
            )
    except Exception as error:  # the run is always finished, even when it fails
        summary = f"The run stopped: {error}"
    call_backend("POST", f"/api/runs/{run_id}/finish", {"summary": summary})
    return summary
