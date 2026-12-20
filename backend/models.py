"""The shapes of the backend's requests and responses."""

from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator


class Status(StrEnum):
    WAITING = "waiting"
    IN_PROGRESS = "in_progress"
    WAITING_FOR_SIGN_OFF = "waiting_for_sign_off"
    DECIDED = "decided"
    LEFT_FOR_HANDLER = "left_for_handler"


class DecisionKind(StrEnum):
    APPROVE = "approve"
    DECLINE = "decline"
    REFER = "refer"


class DocumentName(StrEnum):
    POLICY_WORDING = "policy_wording"
    CLAIMS_MANUAL = "claims_manual"

    @property
    def label(self) -> str:
        """The document's title as people read it, like "Claims manual"."""
        return self.replace("_", " ").capitalize()


class StepKind(StrEnum):
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    MESSAGE = "message"
    READ = "read"
    ERROR = "error"


TodoStatus = Literal["to_do", "in_progress", "done", "left_for_handler"]


class Item(BaseModel):
    description: str
    category: str
    amount: float


class Document(BaseModel):
    name: str
    type: str
    content: str


class Decision(BaseModel):
    decision: DecisionKind
    payout: float
    section: str
    reason: str
    decided_at: str


class Payment(BaseModel):
    amount: float
    paid_at: str
    signed_off_by: str | None


class ClaimSummary(BaseModel):
    claim_id: str
    customer_name: str
    claim_type: str
    summary: str
    amount_claimed: float
    submitted_on: str
    status: Status
    attempts: int
    decision: DecisionKind | None
    payout: float | None


class Claim(BaseModel):
    claim_id: str
    policy_id: str
    customer_id: str
    customer_name: str
    claim_type: str
    submitted_on: str
    incident_date: str
    incident_location: str
    summary: str
    story: str
    items: list[Item]
    amount_claimed: float
    documents: list[Document]
    status: Status
    attempts: int
    thread_id: str | None
    decision: Decision | None
    payment: Payment | None


class Trip(BaseModel):
    destination: str
    departs_on: str
    returns_on: str
    trip_cost: float


class Policy(BaseModel):
    policy_id: str
    customer_id: str
    plan: str
    add_ons: list[str]
    purchased_on: str
    sold_through: str
    trip: Trip
    travelers: list[str]
    status: str


class PreviousClaim(BaseModel):
    claim_id: str
    filed_on: str
    incident_date: str
    claim_type: str
    summary: str
    outcome: str
    amount_paid: float


class Handler(BaseModel):
    handler_id: str
    name: str
    role: str
    can_approve_over_limit: bool


class Step(BaseModel):
    step_id: int
    thread_id: str
    kind: StepKind
    content: str
    created_at: str


class Instructions(BaseModel):
    queue: str
    claim: str


class SectionSummary(BaseModel):
    document: DocumentName
    number: int
    title: str


class Section(SectionSummary):
    document_title: str
    text: str


class SearchResult(SectionSummary):
    lines: list[str]


class StartRequest(BaseModel):
    thread_id: str = Field(min_length=1)


class StepRequest(BaseModel):
    kind: StepKind
    content: str = Field(min_length=1)


class DecisionRequest(BaseModel):
    decision: DecisionKind
    payout: float = Field(
        ge=0, description="In US dollars, 0 for a decline or referral"
    )
    section: str = Field(
        min_length=1, description="The section of the policy wording relied on"
    )
    reason: str = Field(
        min_length=1, description="Two or three sentences explaining the decision"
    )

    @model_validator(mode="after")
    def check_payout(self) -> Self:
        """An approval pays something, and a decline or referral pays nothing."""
        if self.decision == DecisionKind.APPROVE and self.payout == 0:
            raise ValueError("An approval needs a payout above zero")
        if self.decision != DecisionKind.APPROVE and self.payout != 0:
            raise ValueError("A decline or a referral has a payout of zero")
        return self


class PaymentRequest(BaseModel):
    amount: float = Field(gt=0, description="The approved payout in US dollars")


class SignOffRequest(BaseModel):
    handler_id: str


class Todo(BaseModel):
    claim_id: str
    content: str = Field(min_length=1)
    status: TodoStatus


class Run(BaseModel):
    run_id: int
    cap: int
    started_at: str
    finished_at: str | None
    summary: str | None
    claims: list[str] = Field(description="The claims this run has started, in order")
    can_start: list[str] = Field(
        description="The waiting claims the run can still start within its cap"
    )
    todos: list[Todo]


class RunRequest(BaseModel):
    cap: int = Field(ge=1, description="The most claims the run may work")


class TodosRequest(BaseModel):
    todos: list[Todo]

    @model_validator(mode="after")
    def one_item_per_claim(self) -> Self:
        """A to-do list has one item for each claim."""
        claim_ids = [todo.claim_id for todo in self.todos]
        if len(claim_ids) != len(set(claim_ids)):
            raise ValueError("A to-do list has one item for each claim")
        return self


class FinishRequest(BaseModel):
    summary: str = Field(min_length=1)


class ReleaseRequest(BaseModel):
    reason: str = Field(min_length=1, description="What went wrong")
