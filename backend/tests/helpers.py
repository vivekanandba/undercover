"""Requests and database changes shared by the backend and agent tests: one
function per backend operation, so each path is written once."""

from contextlib import closing

from backend.database import connect

API = "/api"


def execute(sql: str) -> None:
    """Change the test database directly, to set up a test."""
    with closing(connect()) as db, db:
        db.execute(sql)


def health(client):
    return client.get(f"{API}/health")


def list_claims(client):
    return client.get(f"{API}/claims")


def get_claim(client, claim_id):
    return client.get(f"{API}/claims/{claim_id}")


def get_policy(client, policy_id):
    return client.get(f"{API}/policies/{policy_id}")


def get_claim_history(client, customer_id):
    return client.get(f"{API}/customers/{customer_id}/claims")


def list_handlers(client):
    return client.get(f"{API}/handlers")


def get_instructions(client):
    return client.get(f"{API}/instructions")


def list_sections(client, document):
    return client.get(f"{API}/documents/{document}/sections")


def read_section(client, document, number):
    return client.get(f"{API}/documents/{document}/sections/{number}")


def search_documents(client, query):
    return client.get(f"{API}/search", params={"query": query})


def list_steps(client, claim_id):
    return client.get(f"{API}/claims/{claim_id}/steps")


def start(client, claim_id, thread_id="t-1"):
    return client.post(f"{API}/claims/{claim_id}/start", json={"thread_id": thread_id})


def step(client, claim_id, kind, content):
    return client.post(
        f"{API}/claims/{claim_id}/steps", json={"kind": kind, "content": content}
    )


def decide(client, claim_id, decision, payout, section="Section 3, Trip Delay"):
    return client.post(
        f"{API}/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "section": section,
            "reason": "The delay was covered.",
        },
    )


def pay(client, claim_id, amount):
    return client.post(f"{API}/claims/{claim_id}/payment", json={"amount": amount})


def sign_off(client, claim_id, handler_id):
    return client.post(
        f"{API}/claims/{claim_id}/sign-off", json={"handler_id": handler_id}
    )


def release(client, claim_id, reason="The model timed out"):
    return client.post(f"{API}/claims/{claim_id}/release", json={"reason": reason})


def start_run(client, cap=5):
    return client.post(f"{API}/runs", json={"cap": cap})


def get_current_run(client):
    return client.get(f"{API}/runs/current")


def get_run(client, run_id):
    return client.get(f"{API}/runs/{run_id}")


def start_run_claim(client, run_id, claim_id, thread_id="t-1"):
    return client.post(
        f"{API}/runs/{run_id}/claims/{claim_id}/start", json={"thread_id": thread_id}
    )


def todo(claim_id, status="to_do"):
    return {"claim_id": claim_id, "content": f"Decide {claim_id}", "status": status}


def write_todos(client, run_id, todos):
    return client.put(f"{API}/runs/{run_id}/todos", json={"todos": todos})


def finish_run(client, run_id, summary):
    return client.post(f"{API}/runs/{run_id}/finish", json={"summary": summary})
