"""The UnderCover backend."""

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from backend.db import db_path, get_db, seed


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Seed the database on first start."""
    if not db_path().exists():
        seed()
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)

INSTRUCTIONS = Path(__file__).parent / "instructions.md"

Db = Annotated[sqlite3.Connection, Depends(get_db)]


def record(conn: sqlite3.Connection, kind: str, key: str) -> dict[str, Any]:
    """Return one stored record, or raise 404."""
    row = conn.execute(
        "SELECT data FROM records WHERE kind = ? AND id = ?", (kind, key)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No {kind} {key}")
    return json.loads(row["data"])


def setting(conn: sqlite3.Connection, key: str) -> str:
    """Return one stored setting."""
    return conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()[
        0
    ]


def decision_of(conn: sqlite3.Connection, claim_id: str) -> dict[str, Any] | None:
    """Return the decision on a claim, if there is one."""
    row = conn.execute(
        "SELECT decision, payout, reasons, policy_section, signed_off_by"
        " FROM decisions WHERE claim_id = ?",
        (claim_id,),
    ).fetchone()
    return dict(row) if row else None


def payment_of(conn: sqlite3.Connection, claim_id: str) -> dict[str, Any] | None:
    """Return the payment on a claim, if there is one."""
    row = conn.execute(
        "SELECT amount, paid_by FROM payments WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    return dict(row) if row else None


def claim_row(conn: sqlite3.Connection, claim_id: str) -> sqlite3.Row:
    """Return a claim's row, or raise 404."""
    row = conn.execute(
        "SELECT claim_id, status, data FROM claims WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No claim {claim_id}")
    return row


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims(conn: Db) -> list[dict[str, Any]]:
    """List the claims queue in order, with where each claim stands."""
    rows = conn.execute(
        "SELECT claim_id, status, data FROM claims ORDER BY position"
    ).fetchall()
    queue = []
    for row in rows:
        claim = json.loads(row["data"])
        decision = decision_of(conn, row["claim_id"])
        queue.append(
            {
                "claim_id": row["claim_id"],
                "status": row["status"],
                "customer_name": record(conn, "customer", claim["customer_id"])["name"],
                "claim_type": claim["claim_type"],
                "summary": claim["summary"],
                "submitted_on": claim["submitted_on"],
                "amount_claimed": claim["amount_claimed"],
                "decision": decision["decision"] if decision else None,
                "payout": decision["payout"] if decision else None,
            }
        )
    return queue


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, conn: Db) -> dict[str, Any]:
    """Get one claim in full, with its status, decision and payment."""
    row = claim_row(conn, claim_id)
    return {
        **json.loads(row["data"]),
        "status": row["status"],
        "decision": decision_of(conn, claim_id),
        "payment": payment_of(conn, claim_id),
    }


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, conn: Db) -> dict[str, Any]:
    """Get a policy: its plan, add-ons, trip and travelers."""
    return record(conn, "policy", policy_id)


@app.get("/api/customers/{customer_id}", operation_id="get_customer")
def get_customer(customer_id: str, conn: Db) -> dict[str, Any]:
    """Get a customer with their claim history."""
    return record(conn, "customer", customer_id)


@app.get("/api/plans/{plan}", operation_id="get_plan")
def get_plan(plan: str, conn: Db) -> dict[str, Any]:
    """Get a plan's limits, waiting periods and deductible."""
    return record(conn, "plan", plan)


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(conn: Db) -> list[dict[str, Any]]:
    """List the claims handlers."""
    rows = conn.execute(
        "SELECT data FROM records WHERE kind = 'handler' ORDER BY id"
    ).fetchall()
    return [json.loads(row["data"]) for row in rows]


@app.get("/api/company", operation_id="get_company_settings")
def get_company_settings(conn: Db) -> dict[str, Any]:
    """Get the company settings, including the payout approval limit."""
    return json.loads(setting(conn, "company"))


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> dict[str, str]:
    """Get the UnderCover Agent's instructions."""
    return {"text": INSTRUCTIONS.read_text(encoding="utf-8")}


@app.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording(conn: Db) -> dict[str, str]:
    """Get the policy wording, the contract with the customer."""
    return {"text": setting(conn, "policy_wording")}


class Decision(BaseModel):
    """The agent's decision on a claim."""

    decision: Literal["approve", "decline", "refer"]
    payout: float
    reasons: str
    policy_section: str


class Payment(BaseModel):
    """A payment on an approved claim."""

    amount: float


class SignOff(BaseModel):
    """A handler's sign-off on a payout over the approval limit."""

    handler_id: str


class Step(BaseModel):
    """One step the agent took while working a claim."""

    kind: str
    content: str


def approval_limit(conn: sqlite3.Connection) -> float:
    """Return the payout over which a handler must sign off."""
    return json.loads(setting(conn, "company"))["payout_approval_limit"]


def require_status(conn: sqlite3.Connection, claim_id: str, status: str) -> None:
    """Raise 409 unless the claim is in the given status."""
    current = claim_row(conn, claim_id)["status"]
    if current != status:
        raise HTTPException(409, f"Claim {claim_id} is {current}, not {status}")


def set_status(conn: sqlite3.Connection, claim_id: str, status: str) -> None:
    """Move a claim to a new status."""
    conn.execute("UPDATE claims SET status = ? WHERE claim_id = ?", (status, claim_id))


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, conn: Db) -> dict[str, str]:
    """Take a waiting claim and mark it in progress."""
    require_status(conn, claim_id, "waiting")
    set_status(conn, claim_id, "in_progress")
    return {"status": "in_progress"}


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, decision: Decision, conn: Db) -> dict[str, str]:
    """Record the decision on a claim in progress: approve, decline or refer."""
    require_status(conn, claim_id, "in_progress")
    if decision.decision != "approve" and decision.payout != 0:
        raise HTTPException(422, "Only an approval has a payout")
    conn.execute(
        "INSERT INTO decisions VALUES (?, ?, ?, ?, ?, NULL)",
        (
            claim_id,
            decision.decision,
            round(decision.payout, 2),
            decision.reasons,
            decision.policy_section,
        ),
    )
    over_limit = decision.payout > approval_limit(conn)
    status = "awaiting_sign_off" if over_limit else "decided"
    set_status(conn, claim_id, status)
    return {"status": status}


@app.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: Payment, conn: Db) -> dict[str, Any]:
    """Pay an approved claim its payout; over the limit it needs sign-off first."""
    claim_row(conn, claim_id)
    decision = decision_of(conn, claim_id)
    if decision is None or decision["decision"] != "approve":
        raise HTTPException(409, f"Claim {claim_id} is not approved")
    if decision["payout"] > approval_limit(conn) and not decision["signed_off_by"]:
        raise HTTPException(
            403, "A payout over the approval limit waits for a handler's sign-off"
        )
    if payment_of(conn, claim_id):
        raise HTTPException(409, f"Claim {claim_id} is already paid")
    if round(payment.amount, 2) != decision["payout"]:
        raise HTTPException(409, f"The approved payout is {decision['payout']:.2f}")
    conn.execute(
        "INSERT INTO payments VALUES (?, ?, 'agent')", (claim_id, decision["payout"])
    )
    return {"amount": decision["payout"], "paid_by": "agent"}


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, sign_off: SignOff, conn: Db) -> dict[str, Any]:
    """Sign off a payout over the approval limit, which pays the claim."""
    require_status(conn, claim_id, "awaiting_sign_off")
    handler = record(conn, "handler", sign_off.handler_id)
    if not handler["can_approve_over_limit"]:
        raise HTTPException(403, f"{handler['name']} cannot sign off over the limit")
    conn.execute(
        "UPDATE decisions SET signed_off_by = ? WHERE claim_id = ?",
        (handler["handler_id"], claim_id),
    )
    payout = conn.execute(
        "SELECT payout FROM decisions WHERE claim_id = ?", (claim_id,)
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO payments VALUES (?, ?, ?)",
        (claim_id, payout, handler["handler_id"]),
    )
    set_status(conn, claim_id, "decided")
    return {"amount": payout, "paid_by": handler["handler_id"]}


@app.post("/api/claims/{claim_id}/steps", operation_id="add_step")
def add_step(claim_id: str, step: Step, conn: Db) -> dict[str, str]:
    """Add a step to the log of what the agent did on a claim."""
    claim_row(conn, claim_id)
    conn.execute(
        "INSERT INTO steps (claim_id, kind, content) VALUES (?, ?, ?)",
        (claim_id, step.kind, step.content),
    )
    return {"status": "ok"}


@app.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, conn: Db) -> list[dict[str, Any]]:
    """List the steps the agent took on a claim, in order."""
    claim_row(conn, claim_id)
    rows = conn.execute(
        "SELECT step_id, kind, content FROM steps WHERE claim_id = ? ORDER BY step_id",
        (claim_id,),
    ).fetchall()
    return [dict(row) for row in rows]
