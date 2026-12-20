"""The agents' tools. Each calls the backend operation it is named after, except
work_claim, which hands a claim to a claim agent through the run's context."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from langchain.tools import ToolRuntime, tool

from agent import api


@dataclass
class ClaimContext:
    """The one claim a claim agent works."""

    claim_id: str


@dataclass
class RunContext:
    """A queue agent's run, and how this run works a claim."""

    run_id: int
    work_claim: Callable[[str], str]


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
def list_sections(document: api.DocumentName) -> str:
    """List the numbered sections of the policy wording or the claims manual."""
    return answer(api.list_sections(document))


@tool(response_format="content_and_artifact")
def read_section(document: api.DocumentName, number: int) -> tuple[str, str]:
    """Read one section of the policy wording or the claims manual in full."""
    section = api.read_section(document, number)
    read = f"{section['document_title']}, section {number}: {section['title']}"
    return answer(section), read


@tool
def search_documents(query: str) -> str:
    """Find the sections of either document that contain every word of the query."""
    return answer(api.search_documents(query))


@tool
def record_decision(
    decision: api.DecisionKind,
    payout: Annotated[float, "In US dollars, and 0 for a decline or a referral"],
    section: Annotated[str, "The sections of the wording and the manual relied on"],
    reason: Annotated[str, "Two or three plain sentences for a colleague"],
    runtime: ToolRuntime[ClaimContext],
) -> str:
    """Record your claim's decision, once; an approval over the limit waits."""
    claim_id = runtime.context.claim_id
    return answer(api.record_decision(claim_id, decision, payout, section, reason))


@tool
def pay_claim(amount: float, runtime: ToolRuntime[ClaimContext]) -> str:
    """Pay your approved claim its payout, unless it needs a handler's sign-off."""
    return answer(api.pay_claim(runtime.context.claim_id, amount))


@tool
def list_claims() -> str:
    """List every claim in the queue, in id order, with its status and decision."""
    return answer(api.list_claims())


@tool
def write_todos(todos: list[api.Todo], runtime: ToolRuntime[RunContext]) -> str:
    """Replace the run's to-do list. Send every item with its current status."""
    return answer(api.write_todos(runtime.context.run_id, todos))


@tool
def work_claim(claim_id: str, runtime: ToolRuntime[RunContext]) -> str:
    """Hand a waiting claim to a fresh claim handler, which replies in one line."""
    return runtime.context.work_claim(claim_id)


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
