"""Stand-ins for the model, shared by the agent tests."""

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

DOWN = [RuntimeError("The provider is down")] * 3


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


def call(name: str, text: str = "", **args: Any) -> AIMessage:
    """A model reply that calls one tool."""
    return AIMessage(
        content=text, tool_calls=[{"name": name, "args": args, "id": f"call-{name}"}]
    )


def decide(decision: str, payout: float, *extra: AIMessage) -> list[AIMessage]:
    """A claim agent's replies: read the claim, decide, then anything extra."""
    return [
        call("get_claim"),
        call(
            "record_decision",
            decision=decision,
            payout=payout,
            section="Wording section 3, Trip Delay",
            reason="The delay was covered.",
        ),
        *extra,
        AIMessage(content=f"Decision: {decision}."),
    ]


def pay(amount: float) -> AIMessage:
    return call("pay_claim", amount=amount)
