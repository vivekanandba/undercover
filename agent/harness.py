"""The harness: builds the queue agent and the claim agent, and runs them."""

import json
import os
import uuid
from collections.abc import Callable
from typing import Any

from dotenv import load_dotenv
from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
    ToolErrorMiddleware,
)
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.runtime import Runtime
from langgraph.types import Command
from pydantic import SecretStr

from agent import api
from agent.tools import CLAIM_TOOLS, QUEUE_TOOLS, ClaimContext, RunContext

load_dotenv(override=True)

DEFAULT_MODEL = "gpt-6-luna"
CLAIM_CALL_LIMIT = 30
QUEUE_CALL_LIMIT = 200
NUDGES = 2
NO_DECISION = "The agent finished without recording a decision"
NO_SUMMARY = "The run finished with no summary."
DOCUMENT_NAMES = {"policy_wording": "Policy wording", "claims_manual": "Claims manual"}


def model() -> ChatOpenAI:
    """Return the OpenAI model named in MODEL_NAME, or GPT-6 Luna by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        api_key=SecretStr(os.environ["OPENAI_API_KEY"]),
        reasoning_effort=None if name else "low",
        # OpenAI takes tools with a reasoning effort only on the Responses API
        use_responses_api=True,
        timeout=120,
    )


def refusal(error: Exception, _: ToolCallRequest) -> str | None:
    """Give the model the backend's refusal, and let any other error stop the run."""
    if isinstance(error, api.ApiError):
        return f"Refused with status {error}"
    return None


class StepRecorder(AgentMiddleware):
    """Records each step of the claim agent's work on its claim, as it happens."""

    def __init__(self, claim_id: str) -> None:
        super().__init__()
        self.claim_id = claim_id

    def after_model(self, state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
        message = state["messages"][-1]
        claim_id = self.claim_id
        if message.text:
            api.record_step(claim_id, "message", message.text)
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                args = ", ".join(
                    f"{k}={json.dumps(v)}" for k, v in call["args"].items()
                )
                api.record_step(claim_id, "tool_call", f"{call['name']}({args})")
        return None

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        result = handler(request)
        if isinstance(result, ToolMessage):
            content = f"{result.name}: {result.text}"
            api.record_step(self.claim_id, "tool_result", content)
            if result.name == "read_section" and result.status == "success":
                api.record_step(self.claim_id, "read", read(json.loads(result.text)))
        return result


def read(section: dict[str, Any]) -> str:
    """Name a section the agent read, like "Claims manual, section 9: Repeat claims"."""
    name = DOCUMENT_NAMES[section["document"]]
    return f"{name}, section {section['number']}: {section['title']}"


def build_agent(
    llm: BaseChatModel,
    tools: list[Any],
    instructions: str,
    context_schema: type,
    call_limit: int,
    *extra: AgentMiddleware[Any, Any, Any],
) -> Any:
    """Build an agent that retries, caps its calls and shows refusals to the model."""
    return create_agent(
        llm,
        tools=tools,
        system_prompt=instructions,
        middleware=[
            *extra,
            ModelRetryMiddleware(max_retries=2, on_failure="error"),
            ModelCallLimitMiddleware(run_limit=call_limit),
            ToolErrorMiddleware(on_error=refusal),
        ],
        context_schema=context_schema,
        checkpointer=InMemorySaver(),
    )


def outcome(claim: dict[str, Any]) -> str:
    """One line for a decided claim, like CLM-1001  approve  $420.00."""
    decision = claim["decision"]
    line = f"{claim['claim_id']}  {decision['decision']}  ${decision['payout']:,.2f}"
    if claim["status"] == "waiting_for_sign_off":
        line += "  (waiting for sign-off)"
    return line


def decide(claim_id: str, thread_id: str, llm: BaseChatModel) -> None:
    """Start a claim and have a fresh claim agent work it."""
    api.start_claim(claim_id, thread_id)
    instructions = api.get_instructions()["claim"]
    agent = build_agent(
        llm,
        CLAIM_TOOLS,
        instructions,
        ClaimContext,
        CLAIM_CALL_LIMIT,
        StepRecorder(claim_id),
    )
    agent.invoke(
        {"messages": [HumanMessage(f"Claim {claim_id}")]},
        {"configurable": {"thread_id": thread_id}},
        context=ClaimContext(claim_id),
    )


def work_claim(claim_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim and report in one line; a failed claim is released, not raised."""
    thread_id = str(uuid.uuid4())
    problem = None
    try:
        decide(claim_id, thread_id, llm or model())
    except Exception as error:  # one failed claim must never stop the queue
        problem = str(error) or type(error).__name__
    try:
        claim = api.get_claim(claim_id)
    except api.ApiError:
        return f"{claim_id}  failed: {problem}"
    if claim["thread_id"] != thread_id:
        return f"{claim_id}  failed: {problem}"
    if claim["decision"] is not None:
        return outcome(claim)
    reason = problem or NO_DECISION
    where = api.release_claim(claim_id, reason)["status"]
    left = "left for a handler" if where == "left_for_handler" else "back in the queue"
    return f"{claim_id}  failed: {reason}, {left}"


def missed(run: RunContext) -> list[str]:
    """Waiting claims the run could still work within its cap."""
    room = max(run.cap - len(run.started), 0)
    return [claim["claim_id"] for claim in api.waiting_claims()][:room]


def drive(llm: BaseChatModel, run: RunContext) -> str:
    """Run the queue agent until no claim within its cap is missed."""
    instructions = api.get_instructions()["queue"]
    agent = build_agent(llm, QUEUE_TOOLS, instructions, RunContext, QUEUE_CALL_LIMIT)
    config: RunnableConfig = {"configurable": {"thread_id": str(uuid.uuid4())}}
    message = f"Please work the queue. This run may work at most {run.cap} claims."
    summary = NO_SUMMARY
    for _ in range(NUDGES + 1):
        state = agent.invoke({"messages": [HumanMessage(message)]}, config, context=run)
        summary = state["messages"][-1].text or summary
        left = missed(run)
        if not left:
            break
        message = (
            f"These claims are still waiting and within the cap: {', '.join(left)}."
            " Work them, then finish with your summary."
        )
    return summary


def work_queue(cap: int | None = None, llm: BaseChatModel | None = None) -> str:
    """Run the queue agent on up to cap waiting claims and return its summary."""
    llm = llm or model()
    cap = cap or max(len(api.waiting_claims()), 1)
    run_id = api.start_run(cap)["run_id"]

    def work(claim_id: str) -> str:
        line = work_claim(claim_id, llm)
        print(line, flush=True)
        return line

    try:
        summary = drive(llm, RunContext(run_id, cap, work))
    except Exception as error:  # the run is always finished, even when it fails
        summary = f"The run stopped: {error}"
    api.finish_run(run_id, summary)
    return summary
