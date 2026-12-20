"""The UnderCover backend's API: one function per operation the agent uses."""

from typing import Any

import httpx

BASE_URL = "http://localhost:8000/api"


class ApiError(Exception):
    """The backend refused a request."""

    def __init__(self, status: int, detail: Any) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status


def client() -> httpx.Client:
    """Return a client for the backend."""
    return httpx.Client(base_url=BASE_URL, timeout=30)


def call(method: str, path: str, **options: Any) -> Any:
    """Send one request and return its JSON, raising ApiError if it's refused."""
    with client() as backend:
        response = backend.request(method, path, **options)
    if response.is_error:
        raise ApiError(response.status_code, response.json()["detail"])
    return response.json()


def list_claims() -> list[dict[str, Any]]:
    return call("GET", "/claims")


def waiting_claims() -> list[dict[str, Any]]:
    """The claims waiting in the queue, in id order: id, type, summary and amount."""
    fields = ["claim_id", "claim_type", "summary", "amount_claimed"]
    return [
        {name: claim[name] for name in fields}
        for claim in list_claims()
        if claim["status"] == "waiting"
    ]


def get_claim(claim_id: str) -> dict[str, Any]:
    return call("GET", f"/claims/{claim_id}")


def get_policy(policy_id: str) -> dict[str, Any]:
    return call("GET", f"/policies/{policy_id}")


def get_claim_history(customer_id: str) -> list[dict[str, Any]]:
    return call("GET", f"/customers/{customer_id}/claims")


def get_instructions() -> dict[str, str]:
    return call("GET", "/instructions")


def list_sections(document: str) -> list[dict[str, Any]]:
    return call("GET", f"/documents/{document}/sections")


def read_section(document: str, number: int) -> dict[str, Any]:
    return call("GET", f"/documents/{document}/sections/{number}")


def search_documents(query: str) -> list[dict[str, Any]]:
    return call("GET", "/search", params={"query": query})


def start_claim(claim_id: str, thread_id: str) -> dict[str, Any]:
    return call("POST", f"/claims/{claim_id}/start", json={"thread_id": thread_id})


def record_step(claim_id: str, kind: str, content: str) -> dict[str, Any]:
    body = {"kind": kind, "content": content}
    return call("POST", f"/claims/{claim_id}/steps", json=body)


def record_decision(
    claim_id: str, decision: str, payout: float, section: str, reason: str
) -> dict[str, Any]:
    body = {
        "decision": decision,
        "payout": payout,
        "section": section,
        "reason": reason,
    }
    return call("POST", f"/claims/{claim_id}/decision", json=body)


def pay_claim(claim_id: str, amount: float) -> dict[str, Any]:
    return call("POST", f"/claims/{claim_id}/payment", json={"amount": amount})


def release_claim(claim_id: str, reason: str) -> dict[str, Any]:
    return call("POST", f"/claims/{claim_id}/release", json={"reason": reason})


def start_run(cap: int) -> dict[str, Any]:
    return call("POST", "/runs", json={"cap": cap})


def write_todos(run_id: int, todos: list[Any]) -> dict[str, Any]:
    return call("PUT", f"/runs/{run_id}/todos", json={"todos": todos})


def finish_run(run_id: int, summary: str) -> dict[str, Any]:
    return call("POST", f"/runs/{run_id}/finish", json={"summary": summary})
