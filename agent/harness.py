"""The harness: builds the queue agent and the claim agent, and runs them."""

import json
import os
import uuid
from collections.abc import Callable
from functools import partial
from typing import Any, cast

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

from agent import api, tools
from agent.tools import CLAIM_TOOLS, QUEUE_TOOLS, ClaimContext, RunContext

DEFAULT_MODEL = "gpt-6-luna"
CLAIM_CALL_LIMIT = 30
QUEUE_CALL_LIMIT = 200
NUDGES = 2
NO_DECISION = "The agent finished without recording a decision"
NO_SUMMARY = "The run finished with no summary."
WHERE_IT_IS = {
    api.WAITING: "back in the queue",
    api.LEFT_FOR_HANDLER: "left for a handler",
    api.IN_PROGRESS: "being worked by another attempt",
}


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


class StepRecorder(AgentMiddleware[AgentState, ClaimContext]):
    """Records each step of a claim agent's work on its claim, as it happens,
    including the section a tool gives as its artifact."""

    def after_model(
        self, state: AgentState, runtime: Runtime[ClaimContext]
    ) -> dict[str, Any] | None:
        claim_id = runtime.context.claim_id
        message = state["messages"][-1]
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
            claim_id = cast(ClaimContext, request.runtime.context).claim_id
            api.record_step(claim_id, "tool_result", f"{result.name}: {result.text}")
            if result.artifact:
                api.record_step(claim_id, "read", result.artifact)
        return result


class ReportPrinter(AgentMiddleware):
    """Prints each claim's one-line report as the queue agent gets it back."""

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        result = handler(request)
        if isinstance(result, ToolMessage) and result.name == tools.work_claim.name:
            print(result.text, flush=True)
        return result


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
            ModelCallLimitMiddleware(thread_limit=call_limit, exit_behavior="error"),
            ToolErrorMiddleware(on_error=refusal),
        ],
        context_schema=context_schema,
        checkpointer=InMemorySaver(),
    )


def new_thread() -> str:
    """A new thread id, so each attempt at a claim starts clean."""
    return str(uuid.uuid4())


def attempt(claim_id: str, thread_id: str, llm: BaseChatModel) -> str | None:
    """Have a fresh claim agent work a started claim, and say what went wrong."""
    try:
        agent = build_agent(
            llm,
            CLAIM_TOOLS,
            api.get_instructions()["claim"],
            ClaimContext,
            CLAIM_CALL_LIMIT,
            StepRecorder(),
        )
        agent.invoke(
            {"messages": [HumanMessage(f"Claim {claim_id}")]},
            {"configurable": {"thread_id": thread_id}},
            context=ClaimContext(claim_id),
        )
    except Exception as error:  # one failed claim must never stop the queue
        return str(error) or type(error).__name__
    return None


def report(claim: dict[str, Any], reason: str) -> str:
    """Say in one line how an attempt ended: its decision, or why it failed."""
    claim_id, status, decision = claim["claim_id"], claim["status"], claim["decision"]
    if decision is None:
        return f"{claim_id}  failed: {reason}, {WHERE_IT_IS[status]}"
    line = f"{claim_id}  {decision['decision']}  ${decision['payout']:,.2f}"
    if status == api.WAITING_FOR_SIGN_OFF:
        return f"{line}  (waiting for sign-off)"
    if decision["decision"] == "approve" and claim["payment"] is None:
        return f"{line}  (approved but not paid)"
    return line


def finish_attempt(claim_id: str, thread_id: str, llm: BaseChatModel) -> str:
    """Work a started claim, release it if it wasn't decided, and report."""
    reason = attempt(claim_id, thread_id, llm) or NO_DECISION
    claim = api.get_claim(claim_id)
    if claim["status"] == api.IN_PROGRESS and claim["thread_id"] == thread_id:
        claim = api.release_claim(claim_id, reason)
    return report(claim, reason)


def work_claim(claim_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim on its own and report in one line."""
    thread_id = new_thread()
    api.start_claim(claim_id, thread_id)
    return finish_attempt(claim_id, thread_id, llm or model())


def work_run_claim(claim_id: str, run_id: int, llm: BaseChatModel) -> str:
    """Work one claim within a run; the backend refuses a claim beyond its cap."""
    thread_id = new_thread()
    api.start_run_claim(run_id, claim_id, thread_id)
    return finish_attempt(claim_id, thread_id, llm)


def waiting() -> int:
    """How many claims are waiting in the queue."""
    return sum(claim["status"] == api.WAITING for claim in api.list_claims())


def drive(llm: BaseChatModel, run: RunContext, cap: int) -> str:
    """Run the queue agent until no claim within its cap is missed."""
    instructions = api.get_instructions()["queue"]
    agent = build_agent(
        llm, QUEUE_TOOLS, instructions, RunContext, QUEUE_CALL_LIMIT, ReportPrinter()
    )
    # One tool call at a time: claims are worked one after another, in the order
    # the agent hands them over, and each line is printed as it comes back.
    config: RunnableConfig = {
        "configurable": {"thread_id": new_thread()},
        "max_concurrency": 1,
    }
    message = f"Please work the queue. This run may work at most {cap} claims."
    summary = NO_SUMMARY
    for _ in range(NUDGES + 1):
        state = agent.invoke({"messages": [HumanMessage(message)]}, config, context=run)
        summary = state["messages"][-1].text or summary
        left = api.get_run(run.run_id)["can_start"]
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
    cap = cap or max(waiting(), 1)
    run_id = api.start_run(cap)["run_id"]
    run = RunContext(run_id, partial(work_run_claim, run_id=run_id, llm=llm))
    try:
        summary = drive(llm, run, cap)
    except Exception as error:  # the run is always finished, even when it fails
        summary = f"The run stopped: {error}"
    api.finish_run(run_id, summary)
    return summary
