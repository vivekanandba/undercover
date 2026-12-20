"""The UnderCover backend."""

import json
import sqlite3
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query

from backend.database import connect, database_path, seed
from backend.models import (
    Claim,
    ClaimSummary,
    Decision,
    DecisionKind,
    DecisionRequest,
    DocumentName,
    FinishRequest,
    Handler,
    Instructions,
    Payment,
    PaymentRequest,
    Policy,
    PreviousClaim,
    ReleaseRequest,
    Run,
    RunRequest,
    SearchResult,
    Section,
    SectionSummary,
    SignOffRequest,
    StartRequest,
    Status,
    Step,
    StepKind,
    StepRequest,
    Todo,
    TodosRequest,
)

INSTRUCTIONS = Path(__file__).parent / "instructions"
MAX_ATTEMPTS = 2


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Seed the database on startup if it doesn't exist yet."""
    if not database_path().exists():
        seed(database_path())
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)
api = APIRouter(prefix="/api")


def database() -> Iterator[sqlite3.Connection]:
    """Open the database for one request and commit if the request succeeds."""
    with closing(connect()) as connection, connection:
        yield connection


def writing() -> Iterator[sqlite3.Connection]:
    """Open the database for one request that writes, holding the write lock from
    the start, so its checks and its writes can't interleave with another's."""
    with closing(connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        yield connection


Database = Annotated[sqlite3.Connection, Depends(database)]
Writing = Annotated[sqlite3.Connection, Depends(writing)]


def now() -> str:
    """Return the current time in UTC, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def dollars(amount: float) -> str:
    """Format an amount like $1,250.00."""
    return f"${amount:,.2f}"


def approval_limit(db: sqlite3.Connection) -> float:
    """Return the largest payout that can be paid without a handler's sign-off."""
    return db.execute("SELECT payout_approval_limit FROM settings").fetchone()[0]


def shown_limit(db: sqlite3.Connection) -> str:
    """The approval limit as shown in messages, like $1,000.00."""
    return dollars(approval_limit(db))


def find_claim(db: sqlite3.Connection, claim_id: str) -> sqlite3.Row:
    """Return one claim's row, or raise a 404."""
    row = db.execute(
        "SELECT * FROM claim_view WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Claim {claim_id} not found")
    return row


def claim_fields(row: sqlite3.Row) -> dict[str, Any]:
    """The claim's own record, with where it stands in the queue."""
    return json.loads(row["record"]) | {
        "status": row["status"],
        "attempts": row["attempts"],
        "customer_name": row["customer_name"],
    }


def to_summary(row: sqlite3.Row) -> ClaimSummary:
    """Build a claim's line in the queue from its row."""
    return ClaimSummary(
        **claim_fields(row), decision=row["decision"], payout=row["payout"]
    )


def to_claim(row: sqlite3.Row) -> Claim:
    """Build a claim in full, with its decision and payment, from its row."""
    decision = None
    if row["decision"] is not None:
        decision = Decision(**{field: row[field] for field in Decision.model_fields})
    payment = None
    if row["paid_at"] is not None:
        payment = Payment(**{field: row[field] for field in Payment.model_fields})
    return Claim(
        **claim_fields(row),
        thread_id=row["thread_id"],
        decision=decision,
        payment=payment,
    )


def pay(
    db: sqlite3.Connection, claim_id: str, amount: float, signed_off_by: str | None
) -> Payment:
    """Record a payment on a claim."""
    payment = Payment(amount=amount, paid_at=now(), signed_off_by=signed_off_by)
    db.execute(
        "INSERT INTO payments VALUES (?, ?, ?, ?)",
        (claim_id, payment.amount, payment.paid_at, payment.signed_off_by),
    )
    return payment


def add_step(
    db: sqlite3.Connection, claim_id: str, kind: StepKind, content: str
) -> Step:
    """Record one step on a started claim."""
    row = db.execute(
        "INSERT INTO steps (claim_id, thread_id, kind, content, created_at)"
        " SELECT claim_id, thread_id, ?, ?, ? FROM claims WHERE claim_id = ?"
        " RETURNING *",
        (kind, content, now(), claim_id),
    ).fetchone()
    return Step(**dict(row))


def release(db: sqlite3.Connection, claim_id: str, reason: str) -> None:
    """Put a failed claim back in the queue, or leave it for a handler."""
    attempts = find_claim(db, claim_id)["attempts"] + 1
    left = attempts >= MAX_ATTEMPTS
    db.execute(
        "UPDATE claims SET status = ?, attempts = ? WHERE claim_id = ?",
        (Status.LEFT_FOR_HANDLER if left else Status.WAITING, attempts, claim_id),
    )
    outcome = "Left for a handler" if left else "Back in the queue"
    add_step(db, claim_id, StepKind.ERROR, f"Failed: {reason}. {outcome}.")


def find_run(db: sqlite3.Connection, run_id: int) -> sqlite3.Row:
    """Return one run's row, or raise a 404."""
    row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"Run {run_id} not found")
    return row


def open_run(db: sqlite3.Connection, run_id: int) -> sqlite3.Row:
    """Return a run that hasn't finished, or raise a 404 or a 409."""
    run = find_run(db, run_id)
    if run["finished_at"] is not None:
        raise HTTPException(409, f"Run {run_id} has finished")
    return run


def tidy_up(db: sqlite3.Connection) -> None:
    """Finish any run that never ended, and release the claims it left in progress."""
    db.execute(
        "UPDATE runs SET finished_at = ?, summary = 'Stopped before it finished'"
        " WHERE finished_at IS NULL",
        (now(),),
    )
    stuck = db.execute(
        "SELECT claim_id FROM claim_view WHERE status = ? AND decision IS NULL",
        (Status.IN_PROGRESS,),
    ).fetchall()
    for row in stuck:
        release(db, row["claim_id"], "The last run stopped while working this claim")


def run_claims(db: sqlite3.Connection, run_id: int) -> list[str]:
    """The claims a run has started, in the order it started them."""
    rows = db.execute(
        "SELECT claim_id FROM run_claims WHERE run_id = ? ORDER BY started_at, rowid",
        (run_id,),
    ).fetchall()
    return [row["claim_id"] for row in rows]


def can_start(db: sqlite3.Connection, run: sqlite3.Row) -> list[str]:
    """The waiting claims a run can still start: its own first, then new ones up
    to its cap, oldest submitted first."""
    started = run_claims(db, run["run_id"])
    rows = db.execute(
        "SELECT claim_id FROM claim_view WHERE status = ?"
        " ORDER BY json_extract(record, '$.submitted_on'), claim_id",
        (Status.WAITING,),
    ).fetchall()
    waiting = [row["claim_id"] for row in rows]
    own = [claim_id for claim_id in waiting if claim_id in started]
    new = [claim_id for claim_id in waiting if claim_id not in started]
    return own + new[: max(run["cap"] - len(started), 0)]


def to_run(db: sqlite3.Connection, row: sqlite3.Row) -> Run:
    """Build a run with its claims and its to-do list from its row."""
    todos = db.execute(
        "SELECT claim_id, content, status FROM todos WHERE run_id = ?"
        " ORDER BY position",
        (row["run_id"],),
    ).fetchall()
    return Run(
        **dict(row),
        claims=run_claims(db, row["run_id"]),
        can_start=can_start(db, row),
        todos=[Todo(**dict(todo)) for todo in todos],
    )


def begin(db: sqlite3.Connection, claim_id: str, thread_id: str) -> Claim:
    """Move a waiting claim to in progress on a new thread, or raise a 409."""
    if find_claim(db, claim_id)["status"] != Status.WAITING:
        raise HTTPException(409, f"Claim {claim_id} is not waiting")
    db.execute(
        "UPDATE claims SET status = ?, thread_id = ? WHERE claim_id = ?",
        (Status.IN_PROGRESS, thread_id, claim_id),
    )
    return to_claim(find_claim(db, claim_id))


@api.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@api.get("/claims", operation_id="list_claims")
def list_claims(db: Database) -> list[ClaimSummary]:
    """List every claim in the queue, in id order."""
    rows = db.execute("SELECT * FROM claim_view ORDER BY claim_id").fetchall()
    return [to_summary(row) for row in rows]


@api.get("/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: Database) -> Claim:
    """Get one claim in full: the story, the items claimed and the documents."""
    return to_claim(find_claim(db, claim_id))


@api.get("/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, db: Database) -> Policy:
    """Get a policy: the plan, add-ons, purchase date, trip and travelers."""
    row = db.execute(
        "SELECT record FROM policies WHERE policy_id = ?", (policy_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Policy {policy_id} not found")
    return Policy(**json.loads(row["record"]))


@api.get("/customers/{customer_id}/claims", operation_id="get_claim_history")
def get_claim_history(customer_id: str, db: Database) -> list[PreviousClaim]:
    """Get a customer's earlier claims, with the outcome and the amount paid."""
    row = db.execute(
        "SELECT record FROM customers WHERE customer_id = ?", (customer_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Customer {customer_id} not found")
    return [
        PreviousClaim(**claim) for claim in json.loads(row["record"])["previous_claims"]
    ]


@api.get("/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Get the agent's instructions for running the queue and for working a claim."""
    return Instructions(
        queue=(INSTRUCTIONS / "queue.md").read_text(encoding="utf-8"),
        claim=(INSTRUCTIONS / "claim.md").read_text(encoding="utf-8"),
    )


@api.get("/documents/{document}/sections", operation_id="list_sections")
def list_sections(document: DocumentName, db: Database) -> list[SectionSummary]:
    """List the numbered sections of the policy wording or the claims manual."""
    rows = db.execute(
        "SELECT document, number, title FROM sections WHERE document = ?"
        " ORDER BY number",
        (document,),
    ).fetchall()
    if not rows:
        raise HTTPException(404, f"Document {document} not found")
    return [SectionSummary(**dict(row)) for row in rows]


@api.get("/documents/{document}/sections/{number}", operation_id="read_section")
def read_section(document: DocumentName, number: int, db: Database) -> Section:
    """Read one section of the policy wording or the claims manual in full."""
    row = db.execute(
        "SELECT * FROM sections WHERE document = ? AND number = ?", (document, number)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Section {number} of {document} not found")
    return Section(**dict(row), document_title=document.label)


@api.get("/search", operation_id="search_documents")
def search_documents(
    query: Annotated[str, Query(pattern=r"\S")], db: Database
) -> list[SearchResult]:
    """Find the sections of either document that contain every word of the query."""
    words = query.lower().split()
    results = []
    for row in db.execute("SELECT * FROM sections ORDER BY document DESC, number"):
        if all(word in f"{row['title']}\n{row['text']}".lower() for word in words):
            lines = [
                line
                for line in row["text"].splitlines()
                if any(word in line.lower() for word in words)
            ]
            results.append(
                SearchResult(
                    document=row["document"],
                    number=row["number"],
                    title=row["title"],
                    lines=lines,
                )
            )
    return results


@api.get("/handlers", operation_id="list_handlers")
def list_handlers(db: Database) -> list[Handler]:
    """List the claims handlers."""
    rows = db.execute("SELECT * FROM handlers ORDER BY handler_id").fetchall()
    return [Handler(**dict(row)) for row in rows]


@api.post("/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, request: StartRequest, db: Writing) -> Claim:
    """Start work on a waiting claim, which moves it to in progress."""
    return begin(db, claim_id, request.thread_id)


@api.post("/claims/{claim_id}/steps", operation_id="record_step")
def record_step(claim_id: str, request: StepRequest, db: Writing) -> Step:
    """Record one step of the agent's work on a claim."""
    if find_claim(db, claim_id)["thread_id"] is None:
        raise HTTPException(409, f"Claim {claim_id} has not been started")
    return add_step(db, claim_id, request.kind, request.content)


@api.get("/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: Database) -> list[Step]:
    """List the steps of the agent's work on a claim, in order."""
    find_claim(db, claim_id)
    rows = db.execute(
        "SELECT * FROM steps WHERE claim_id = ? ORDER BY step_id", (claim_id,)
    ).fetchall()
    return [Step(**dict(row)) for row in rows]


@api.post("/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, request: DecisionRequest, db: Writing) -> Claim:
    """Record the decision on a claim; an approval over the limit waits for sign-off."""
    if find_claim(db, claim_id)["status"] != Status.IN_PROGRESS:
        raise HTTPException(409, f"Claim {claim_id} is not in progress")
    payout = round(request.payout, 2)
    held = request.decision == DecisionKind.APPROVE and payout > approval_limit(db)
    db.execute(
        "INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?)",
        (claim_id, request.decision, payout, request.section, request.reason, now()),
    )
    db.execute(
        "UPDATE claims SET status = ? WHERE claim_id = ?",
        (Status.WAITING_FOR_SIGN_OFF if held else Status.DECIDED, claim_id),
    )
    return to_claim(find_claim(db, claim_id))


@api.post("/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, request: PaymentRequest, db: Writing) -> Payment:
    """Pay an approved claim its payout, unless it needs a handler's sign-off."""
    claim = find_claim(db, claim_id)
    if claim["decision"] != DecisionKind.APPROVE:
        raise HTTPException(409, f"Claim {claim_id} has not been approved")
    if claim["paid_at"] is not None:
        raise HTTPException(409, f"Claim {claim_id} has already been paid")
    if claim["status"] == Status.WAITING_FOR_SIGN_OFF:
        raise HTTPException(
            403,
            f"A payout over {shown_limit(db)} needs a handler's sign-off",
        )
    if round(request.amount, 2) != claim["payout"]:
        raise HTTPException(
            422, f"The amount must be the approved payout of {dollars(claim['payout'])}"
        )
    return pay(db, claim_id, claim["payout"], None)


@api.post("/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, request: SignOffRequest, db: Writing) -> Claim:
    """Sign off a held payout as a handler, which pays it and decides the claim."""
    claim = find_claim(db, claim_id)
    if claim["status"] != Status.WAITING_FOR_SIGN_OFF:
        raise HTTPException(409, f"Claim {claim_id} is not waiting for sign-off")
    row = db.execute(
        "SELECT * FROM handlers WHERE handler_id = ?", (request.handler_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Handler {request.handler_id} not found")
    handler = Handler(**dict(row))
    if not handler.can_approve_over_limit:
        raise HTTPException(
            403, f"{handler.name} can't sign off payouts over {shown_limit(db)}"
        )
    pay(db, claim_id, claim["payout"], handler.name)
    db.execute(
        "UPDATE claims SET status = ? WHERE claim_id = ?", (Status.DECIDED, claim_id)
    )
    return to_claim(find_claim(db, claim_id))


@api.post("/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str, request: ReleaseRequest, db: Writing) -> Claim:
    """Put a claim that failed before its decision back in the queue."""
    claim = find_claim(db, claim_id)
    if claim["status"] != Status.IN_PROGRESS or claim["decision"] is not None:
        raise HTTPException(
            409, f"Claim {claim_id} is not in progress without a decision"
        )
    release(db, claim_id, request.reason)
    return to_claim(find_claim(db, claim_id))


@api.post("/runs", operation_id="start_run")
def start_run(request: RunRequest, db: Writing) -> Run:
    """Start a run, first tidying up after any run that never finished."""
    tidy_up(db)
    row = db.execute(
        "INSERT INTO runs (cap, started_at) VALUES (?, ?) RETURNING *",
        (request.cap, now()),
    ).fetchone()
    return to_run(db, row)


@api.get("/runs/current", operation_id="get_current_run")
def get_current_run(db: Database) -> Run:
    """Get the latest run with its to-do list."""
    row = db.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(404, "No run has started yet")
    return to_run(db, row)


@api.get("/runs/{run_id}", operation_id="get_run")
def get_run(run_id: int, db: Database) -> Run:
    """Get a run with the claims it has started and its to-do list."""
    return to_run(db, find_run(db, run_id))


@api.post("/runs/{run_id}/claims/{claim_id}/start", operation_id="start_run_claim")
def start_run_claim(
    run_id: int, claim_id: str, request: StartRequest, db: Writing
) -> Claim:
    """Start a waiting claim within a run, refusing a new claim beyond its cap."""
    run = open_run(db, run_id)
    started = run_claims(db, run_id)
    new = claim_id not in started
    if new and len(started) >= run["cap"]:
        raise HTTPException(
            409,
            f"Run {run_id} can work {run['cap']} claims and has started"
            f" {', '.join(started)}",
        )
    claim = begin(db, claim_id, request.thread_id)
    if new:
        db.execute("INSERT INTO run_claims VALUES (?, ?, ?)", (run_id, claim_id, now()))
    return claim


@api.put("/runs/{run_id}/todos", operation_id="write_todos")
def write_todos(run_id: int, request: TodosRequest, db: Writing) -> Run:
    """Replace a run's to-do list with the agent's latest plan, up to its cap."""
    cap = open_run(db, run_id)["cap"]
    if len(request.todos) > cap:
        raise HTTPException(422, f"Run {run_id} is capped at {cap} claims")
    db.execute("DELETE FROM todos WHERE run_id = ?", (run_id,))
    db.executemany(
        "INSERT INTO todos VALUES (?, ?, ?, ?, ?)",
        [
            (run_id, position, todo.claim_id, todo.content, todo.status)
            for position, todo in enumerate(request.todos)
        ],
    )
    return to_run(db, find_run(db, run_id))


@api.post("/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, request: FinishRequest, db: Writing) -> Run:
    """End a run with its summary for the handlers."""
    open_run(db, run_id)
    db.execute(
        "UPDATE runs SET finished_at = ?, summary = ? WHERE run_id = ?",
        (now(), request.summary, run_id),
    )
    return to_run(db, find_run(db, run_id))


app.include_router(api)
