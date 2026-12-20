"""Requests and database changes shared by the backend and agent tests."""

from contextlib import closing

from backend.database import connect


def execute(sql: str) -> None:
    """Change the test database directly, to set up a test."""
    with closing(connect()) as db, db:
        db.execute(sql)


def start(client, claim_id, thread_id="t-1"):
    return client.post(f"/api/claims/{claim_id}/start", json={"thread_id": thread_id})


def step(client, claim_id, kind, content):
    return client.post(
        f"/api/claims/{claim_id}/steps", json={"kind": kind, "content": content}
    )


def decide(client, claim_id, decision, payout, section="Section 3, Trip Delay"):
    return client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "section": section,
            "reason": "The delay was covered.",
        },
    )


def pay(client, claim_id, amount):
    return client.post(f"/api/claims/{claim_id}/payment", json={"amount": amount})


def sign_off(client, claim_id, handler_id):
    return client.post(
        f"/api/claims/{claim_id}/sign-off", json={"handler_id": handler_id}
    )


def release(client, claim_id, reason="The model timed out"):
    return client.post(f"/api/claims/{claim_id}/release", json={"reason": reason})


def start_run(client, cap=5):
    return client.post("/api/runs", json={"cap": cap})


def todo(claim_id, status="to_do"):
    return {"claim_id": claim_id, "content": f"Decide {claim_id}", "status": status}


def write_todos(client, run_id, todos):
    return client.put(f"/api/runs/{run_id}/todos", json={"todos": todos})


def finish_run(client, run_id, summary):
    return client.post(f"/api/runs/{run_id}/finish", json={"summary": summary})
