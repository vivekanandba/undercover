from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from backend.database import connect
from backend.tests.helpers import (
    decide,
    execute,
    finish_run,
    get_claim,
    get_current_run,
    get_run,
    list_claims,
    list_steps,
    release,
    start,
    start_run,
    start_run_claim,
    todo,
    write_todos,
)


def test_no_run_before_the_first(client):
    assert get_current_run(client).status_code == 404


def test_start_run(client):
    run = start_run(client).json()
    assert run["cap"] == 5
    assert run["finished_at"] is None
    assert run["summary"] is None
    assert run["claims"] == []
    assert run["todos"] == []
    assert get_current_run(client).json() == run


def test_start_run_needs_a_cap_of_at_least_one(client):
    assert start_run(client, 0).status_code == 422


def test_write_todos_replaces_the_list(client):
    run_id = start_run(client).json()["run_id"]
    three = [todo("CLM-1001"), todo("CLM-1002", "in_progress"), todo("CLM-1003")]
    response = write_todos(client, run_id, three)
    assert response.status_code == 200
    assert get_current_run(client).json()["todos"] == three
    two = [todo("CLM-1001", "done"), todo("CLM-1002", "left_for_handler")]
    write_todos(client, run_id, two)
    assert get_current_run(client).json()["todos"] == two


def test_write_todos_checks_the_status_and_the_run(client):
    run_id = start_run(client).json()["run_id"]
    bad = [todo("CLM-1001", "maybe")]
    assert write_todos(client, run_id, bad).status_code == 422
    none = write_todos(client, 99, [])
    assert none.status_code == 404


def test_finish_run(client):
    run_id = start_run(client).json()["run_id"]
    response = finish_run(client, run_id, "All done.")
    assert response.json()["summary"] == "All done."
    assert response.json()["finished_at"] is not None
    again = finish_run(client, run_id, "Again.")
    assert again.status_code == 409
    late = write_todos(client, run_id, [])
    assert late.status_code == 409
    assert finish_run(client, 99, "x").status_code == 404
    empty = start_run(client, 1).json()["run_id"]
    assert finish_run(client, empty, "").status_code == 422


def test_release_puts_a_claim_back_then_leaves_it_for_a_handler(client):
    start(client, "CLM-1001")
    claim = release(client, "CLM-1001").json()
    assert claim["status"] == "waiting"
    assert claim["attempts"] == 1
    steps = list_steps(client, "CLM-1001").json()
    assert steps[-1]["kind"] == "error"
    assert steps[-1]["content"] == "Failed: The model timed out. Back in the queue."

    start(client, "CLM-1001")
    claim = release(client, "CLM-1001").json()
    assert claim["status"] == "left_for_handler"
    assert claim["attempts"] == 2
    steps = list_steps(client, "CLM-1001").json()
    assert steps[-1]["content"].endswith("Left for a handler.")
    assert start(client, "CLM-1001").status_code == 409


@pytest.mark.parametrize("decided", [False, True])
def test_release_needs_a_claim_in_progress_without_a_decision(client, decided):
    if decided:
        start(client, "CLM-1001")
        decide(client, "CLM-1001", "decline", 0)
    assert release(client, "CLM-1001").status_code == 409
    claim = get_claim(client, "CLM-1001").json()
    assert claim["attempts"] == 0
    assert (claim["decision"] is not None) == decided


def test_release_needs_a_reason_and_a_known_claim(client):
    start(client, "CLM-1001")
    assert release(client, "CLM-1001", "").status_code == 422
    assert release(client, "CLM-9999").status_code == 404


def test_start_run_tidies_up_after_a_run_that_stopped(client):
    first = start_run(client).json()["run_id"]
    start(client, "CLM-1002")
    start(client, "CLM-1003")
    decide(client, "CLM-1003", "decline", 0)
    second = start_run(client).json()
    assert second["run_id"] != first
    claims = {c["claim_id"]: c for c in list_claims(client).json()}
    assert claims["CLM-1002"]["status"] == "waiting"
    assert claims["CLM-1002"]["attempts"] == 1
    assert claims["CLM-1003"]["status"] == "decided"
    assert claims["CLM-1003"]["attempts"] == 0
    steps = list_steps(client, "CLM-1002").json()
    assert "The last run stopped while working this claim" in steps[-1]["content"]
    with closing(connect()) as db:
        summary = db.execute(
            "SELECT summary FROM runs WHERE run_id = ?", (first,)
        ).fetchone()[0]
    assert summary == "Stopped before it finished"


def test_write_todos_keeps_to_the_cap(client):
    run_id = start_run(client, 2).json()["run_id"]
    three = [todo("CLM-1001"), todo("CLM-1002"), todo("CLM-1003")]
    response = write_todos(client, run_id, three)
    assert response.status_code == 422
    assert response.json()["detail"] == f"Run {run_id} is capped at 2 claims"
    assert write_todos(client, run_id, three[:2]).status_code == 200


def test_a_run_starts_claims_up_to_its_cap(client):
    run_id = start_run(client, 2).json()["run_id"]
    assert start_run_claim(client, run_id, "CLM-1001").status_code == 200
    assert start_run_claim(client, run_id, "CLM-1002").status_code == 200
    third = start_run_claim(client, run_id, "CLM-1003")
    assert third.status_code == 409
    assert third.json()["detail"] == (
        f"Run {run_id} can work 2 claims and has started CLM-1001, CLM-1002"
    )
    assert get_claim(client, "CLM-1003").json()["status"] == "waiting"
    assert get_run(client, run_id).json()["claims"] == ["CLM-1001", "CLM-1002"]


def test_a_released_claim_can_start_again_within_the_run(client):
    run_id = start_run(client, 1).json()["run_id"]
    start_run_claim(client, run_id, "CLM-1001")
    release(client, "CLM-1001")
    again = start_run_claim(client, run_id, "CLM-1001", "t-2")
    assert again.status_code == 200
    assert get_run(client, run_id).json()["claims"] == ["CLM-1001"]


def test_a_run_starts_only_waiting_claims_while_it_is_open(client):
    run_id = start_run(client).json()["run_id"]
    start(client, "CLM-1001")
    refused = start_run_claim(client, run_id, "CLM-1001")
    assert refused.status_code == 409
    assert get_run(client, run_id).json()["claims"] == []
    finish_run(client, run_id, "Done.")
    assert start_run_claim(client, run_id, "CLM-1002").status_code == 409
    assert get_run(client, 99).status_code == 404


def test_a_to_do_list_has_one_item_per_claim(client):
    run_id = start_run(client).json()["run_id"]
    twice = [todo("CLM-1001"), todo("CLM-1001", "done")]
    assert write_todos(client, run_id, twice).status_code == 422


def test_two_claims_started_at_once_keep_to_the_cap(client):
    run_id = start_run(client, 1).json()["run_id"]
    claim_ids = [f"CLM-10{n:02d}" for n in range(1, 9)]
    with ThreadPoolExecutor(len(claim_ids)) as pool:
        codes = list(
            pool.map(
                lambda claim_id: start_run_claim(client, run_id, claim_id).status_code,
                claim_ids,
            )
        )
    assert sorted(codes) == [200] + [409] * 7
    assert len(get_run(client, run_id).json()["claims"]) == 1


def test_a_run_can_start_its_own_waiting_claims_then_new_ones(client):
    execute(
        "UPDATE claims SET status = 'decided'"
        " WHERE claim_id NOT IN ('CLM-1001', 'CLM-1002', 'CLM-1003')"
    )
    run_id = start_run(client, 2).json()["run_id"]
    assert get_run(client, run_id).json()["can_start"] == ["CLM-1001", "CLM-1003"]
    start_run_claim(client, run_id, "CLM-1003")
    release(client, "CLM-1003")
    start_run_claim(client, run_id, "CLM-1001")
    decide(client, "CLM-1001", "decline", 0)
    assert get_run(client, run_id).json()["can_start"] == ["CLM-1003"]
