"""Working the queue: each waiting claim goes to a fresh claim agent."""

from agent.claim import work_claim
from agent.main import call_backend


def work_queue() -> None:
    """Work every waiting claim in queue order, printing each claim's line."""
    for claim in call_backend("GET", "/api/claims"):
        if claim["status"] == "waiting":
            print(work_claim(claim["claim_id"]), flush=True)
