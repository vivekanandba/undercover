import sqlite3
from contextlib import closing

import pytest

from backend.tests.test_workflow import decide, start


def release(client, claim_id, reason="The model timed out"):
    return client.post(f"/api/claims/{claim_id}/release", json={"reason": reason})


def todo(claim_id, status="to_do"):
    return {"claim_id": claim_id, "content": f"Decide {claim_id}", "status": status}


def start_run(client, cap=5):
    return client.post("/api/runs", json={"cap": cap}).json()


def test_no_run_before_the_first(client):
    assert client.get("/api/runs/current").status_code == 404


def test_start_run(client):
    run = start_run(client)
    assert run["cap"] == 5
    assert run["finished_at"] is None
    assert run["summary"] is None
    assert run["todos"] == []
    assert client.get("/api/runs/current").json() == run


def test_start_run_needs_a_cap_of_at_least_one(client):
    assert client.post("/api/runs", json={"cap": 0}).status_code == 422


def test_write_todos_replaces_the_list(client):
    run_id = start_run(client)["run_id"]
    three = [todo("CLM-1001"), todo("CLM-1002", "in_progress"), todo("CLM-1003")]
    response = client.put(f"/api/runs/{run_id}/todos", json={"todos": three})
    assert response.status_code == 200
    assert client.get("/api/runs/current").json()["todos"] == three
    two = [todo("CLM-1001", "done"), todo("CLM-1002", "left_for_handler")]
    client.put(f"/api/runs/{run_id}/todos", json={"todos": two})
    assert client.get("/api/runs/current").json()["todos"] == two


def test_write_todos_checks_the_status_and_the_run(client):
    run_id = start_run(client)["run_id"]
    bad = [todo("CLM-1001", "maybe")]
    assert (
        client.put(f"/api/runs/{run_id}/todos", json={"todos": bad}).status_code == 422
    )
    none = client.put("/api/runs/99/todos", json={"todos": []})
    assert none.status_code == 404


def test_finish_run(client):
    run_id = start_run(client)["run_id"]
    response = client.post(f"/api/runs/{run_id}/finish", json={"summary": "All done."})
    assert response.json()["summary"] == "All done."
    assert response.json()["finished_at"] is not None
    again = client.post(f"/api/runs/{run_id}/finish", json={"summary": "Again."})
    assert again.status_code == 409
    late = client.put(f"/api/runs/{run_id}/todos", json={"todos": []})
    assert late.status_code == 409
    assert client.post("/api/runs/99/finish", json={"summary": "x"}).status_code == 404
    empty = client.post("/api/runs", json={"cap": 1}).json()["run_id"]
    assert (
        client.post(f"/api/runs/{empty}/finish", json={"summary": ""}).status_code
        == 422
    )


def test_release_puts_a_claim_back_then_leaves_it_for_a_handler(client):
    start(client, "CLM-1001")
    claim = release(client, "CLM-1001").json()
    assert claim["status"] == "waiting"
    assert claim["attempts"] == 1
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert steps[-1]["kind"] == "error"
    assert steps[-1]["content"] == "Failed: The model timed out. Back in the queue."

    start(client, "CLM-1001")
    claim = release(client, "CLM-1001").json()
    assert claim["status"] == "left_for_handler"
    assert claim["attempts"] == 2
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert steps[-1]["content"].endswith("Left for a handler.")
    assert start(client, "CLM-1001").status_code == 409


@pytest.mark.parametrize("decided", [False, True])
def test_release_needs_a_claim_in_progress_without_a_decision(client, decided):
    if decided:
        start(client, "CLM-1001")
        decide(client, "CLM-1001", "decline", 0)
    assert release(client, "CLM-1001").status_code == 409
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["attempts"] == 0
    assert (claim["decision"] is not None) == decided


def test_release_needs_a_reason_and_a_known_claim(client):
    start(client, "CLM-1001")
    assert release(client, "CLM-1001", "").status_code == 422
    assert release(client, "CLM-9999").status_code == 404


def test_start_run_tidies_up_after_a_run_that_stopped(client, database):
    first = start_run(client)["run_id"]
    start(client, "CLM-1002")
    start(client, "CLM-1003")
    decide(client, "CLM-1003", "decline", 0)
    second = start_run(client)
    assert second["run_id"] != first
    claims = {c["claim_id"]: c for c in client.get("/api/claims").json()}
    assert claims["CLM-1002"]["status"] == "waiting"
    assert claims["CLM-1002"]["attempts"] == 1
    assert claims["CLM-1003"]["status"] == "decided"
    assert claims["CLM-1003"]["attempts"] == 0
    steps = client.get("/api/claims/CLM-1002/steps").json()
    assert "The last run stopped while working this claim" in steps[-1]["content"]
    with closing(sqlite3.connect(database)) as db:
        summary = db.execute(
            "SELECT summary FROM runs WHERE run_id = ?", (first,)
        ).fetchone()[0]
    assert summary == "Stopped before it finished"
