"""The agents' tools, each named after the backend operation it calls."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

from langchain.tools import ToolRuntime, tool

from agent import api

Document = Literal["policy_wording", "claims_manual"]


@dataclass
class ClaimContext:
    """What the claim agent's tools know: the one claim it is working."""

    claim_id: str


@dataclass
class RunContext:
    """What the queue agent's tools know: the run, its cap and how to work a claim."""

    run_id: int
    cap: int
    work_claim: Callable[[str], str]
    started: set[str] = field(default_factory=set)


class Todo(TypedDict):
    claim_id: str
    content: str
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


def answer(result: Any) -> str:
    """Give the model the backend's answer as JSON."""
    return json.dumps(result)


@tool
def get_claim(runtime: ToolRuntime[ClaimContext]) -> str:
    """Get your claim in full: the story, the items claimed and the documents."""
    return answer(api.get_claim(runtime.context.claim_id))


@tool
def get_policy(policy_id: str) -> str:
    """Get a policy: the plan, add-ons, purchase date, trip and travelers."""
    return answer(api.get_policy(policy_id))


@tool
def get_claim_history(customer_id: str) -> str:
    """Get a customer's earlier claims, with the outcome and the amount paid."""
    return answer(api.get_claim_history(customer_id))


@tool
def list_sections(document: Document) -> str:
    """List the numbered sections of the policy wording or the claims manual."""
    return answer(api.list_sections(document))


@tool
def read_section(document: Document, number: int) -> str:
    """Read one section of the policy wording or the claims manual in full."""
    return answer(api.read_section(document, number))


@tool
def search_documents(query: str) -> str:
    """Find the sections of either document that contain every word of the query."""
    return answer(api.search_documents(query))


@tool
def record_decision(
    decision: Literal["approve", "decline", "refer"],
    payout: float,
    section: str,
    reason: str,
    runtime: ToolRuntime[ClaimContext],
) -> str:
    """Record your claim's decision; an approval over the limit waits for sign-off."""
    claim_id = runtime.context.claim_id
    return answer(api.record_decision(claim_id, decision, payout, section, reason))


@tool
def pay_claim(amount: float, runtime: ToolRuntime[ClaimContext]) -> str:
    """Pay your approved claim its payout, unless it needs a handler's sign-off."""
    return answer(api.pay_claim(runtime.context.claim_id, amount))


@tool
def list_claims() -> str:
    """List the claims waiting in the queue: id, type, summary and amount."""
    return answer(api.waiting_claims())


@tool
def write_todos(todos: list[Todo], runtime: ToolRuntime[RunContext]) -> str:
    """Replace the run's to-do list. Send every item with its current status."""
    return answer(api.write_todos(runtime.context.run_id, list(todos)))


@tool
def work_claim(claim_id: str, runtime: ToolRuntime[RunContext]) -> str:
    """Hand a waiting claim to a fresh claim handler, which replies in one line."""
    run = runtime.context
    if claim_id not in run.started and len(run.started) >= run.cap:
        return f"Refused: this run is capped at {run.cap} claims"
    if claim_id not in {claim["claim_id"] for claim in api.waiting_claims()}:
        return f"Refused: {claim_id} is not waiting in the queue"
    run.started.add(claim_id)
    return run.work_claim(claim_id)


CLAIM_TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    list_sections,
    read_section,
    search_documents,
    record_decision,
    pay_claim,
]
QUEUE_TOOLS = [list_claims, write_todos, work_claim]
