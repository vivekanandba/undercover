import pytest
from langchain_core.messages import AIMessage, HumanMessage

from agent import __main__ as cli
from agent import harness
from agent.tests.stubs import DOWN, StubModel, call, decide
from agent.tools import QUEUE_TOOLS
from backend.tests.helpers import (
    execute,
    get_claim,
    get_current_run,
    get_instructions,
    list_claims,
)


@pytest.fixture
def three_waiting():
    """Leave only CLM-1001, CLM-1002 and CLM-1003 waiting in the queue."""
    execute(
        "UPDATE claims SET status = 'decided'"
        " WHERE claim_id NOT IN ('CLM-1001', 'CLM-1002', 'CLM-1003')"
    )


def todos(**statuses):
    return call(
        "write_todos",
        todos=[
            {"claim_id": f"CLM-{key[1:]}", "content": f"Decide {key}", "status": status}
            for key, status in statuses.items()
        ],
    )


def work(claim_id, *claim_replies):
    return [call("work_claim", claim_id=claim_id), *claim_replies]


def refer(claim_id):
    return work(claim_id, *decide("refer", 0))


def summary(text="Summary: all decided."):
    return AIMessage(content=text)


def current_run(client):
    return get_current_run(client).json()


def statuses(client):
    return {c["claim_id"]: c["status"] for c in list_claims(client).json()}


def test_queue_tools_and_instructions(client):
    assert [t.name for t in QUEUE_TOOLS] == ["list_claims", "write_todos", "work_claim"]
    stub = StubModel(replies=[summary(), summary(), summary()])
    assert harness.work_queue(1, stub) == "Summary: all decided."
    system, request = stub.prompts[0]
    assert system.content == get_instructions(client).json()["queue"]
    assert request.text == "Please work the queue. This run may work at most 1 claims."


def test_the_to_do_list_is_kept(client, three_waiting, capsys):
    stub = StubModel(
        replies=[
            call("list_claims"),
            todos(c1001="to_do", c1002="to_do", c1003="to_do"),
            *refer("CLM-1001"),
            *refer("CLM-1002"),
            *refer("CLM-1003"),
            todos(c1001="done", c1002="done", c1003="done"),
            summary(),
        ]
    )
    assert harness.work_queue(None, stub) == "Summary: all decided."
    assert '"claim_id": "CLM-1001"' in stub.prompts[1][-1].text
    run = current_run(client)
    assert run["cap"] == 3
    assert [t["status"] for t in run["todos"]] == ["done"] * 3
    assert run["summary"] == "Summary: all decided."
    assert run["finished_at"] is not None
    assert capsys.readouterr().out.splitlines() == [
        "CLM-1001  refer  $0.00",
        "CLM-1002  refer  $0.00",
        "CLM-1003  refer  $0.00",
    ]


def test_the_cap_on_a_run(client):
    ids = [f"CLM-{n}" for n in range(1001, 1007)]
    stub = StubModel(
        replies=[
            *(reply for claim_id in ids[:5] for reply in refer(claim_id)),
            call("work_claim", claim_id=ids[5]),
            summary(),
        ]
    )
    harness.work_queue(5, stub)
    run_id = current_run(client)["run_id"]
    assert stub.prompts[-1][-1].text == (
        f"Refused with status 409: Run {run_id} can work 5 claims and has started"
        f" {', '.join(ids[:5])}"
    )
    shown = list(statuses(client).values())
    assert (shown.count("decided"), shown.count("waiting")) == (5, 20)


def test_a_claim_that_is_not_waiting_is_refused(client, three_waiting):
    stub = StubModel(replies=[call("work_claim", claim_id="CLM-1010"), summary()])
    harness.work_queue(1, stub)
    assert stub.prompts[1][-1].text == (
        "Refused with status 409: Claim CLM-1010 is not waiting"
    )


def test_a_failed_claim_does_not_stop_the_run_and_is_tried_again(client, three_waiting):
    stub = StubModel(
        replies=[
            *work("CLM-1001", *DOWN),
            *refer("CLM-1002"),
            *refer("CLM-1003"),
            *refer("CLM-1001"),
            summary(),
        ]
    )
    harness.work_queue(3, stub)
    assert stub.prompts[4][-1].text == (
        "CLM-1001  failed: The provider is down, back in the queue"
    )
    assert set(statuses(client).values()) == {"decided"}
    assert get_claim(client, "CLM-1001").json()["attempts"] == 1


def test_a_claim_that_fails_twice_is_left_for_a_handler(client, three_waiting):
    stub = StubModel(
        replies=[
            *work("CLM-1001", *DOWN),
            *work("CLM-1001", *DOWN),
            todos(c1001="left_for_handler"),
            *refer("CLM-1002"),
            *refer("CLM-1003"),
            summary(),
        ]
    )
    harness.work_queue(3, stub)
    assert statuses(client)["CLM-1001"] == "left_for_handler"
    run = current_run(client)
    assert run["todos"][0]["status"] == "left_for_handler"
    assert run["finished_at"] is not None


def test_the_check_for_missed_claims(client, three_waiting):
    stub = StubModel(
        replies=[
            *refer("CLM-1001"),
            *refer("CLM-1002"),
            summary("Done, I think."),
            *refer("CLM-1003"),
            summary("Now everything is done."),
        ]
    )
    assert harness.work_queue(3, stub) == "Now everything is done."
    nudge = [m for m in stub.prompts[-1] if isinstance(m, HumanMessage)][-1]
    assert nudge.text.startswith(
        "These claims are still waiting and within the cap: CLM-1003."
    )
    assert set(statuses(client).values()) == {"decided"}


def test_the_check_names_a_failed_claim_when_the_cap_is_used(client, three_waiting):
    stub = StubModel(
        replies=[
            *work("CLM-1001", *DOWN),
            *refer("CLM-1002"),
            *refer("CLM-1003"),
            summary("Done, I think."),
            *refer("CLM-1001"),
            summary("Now everything is done."),
        ]
    )
    assert harness.work_queue(3, stub) == "Now everything is done."
    nudge = [m for m in stub.prompts[-1] if isinstance(m, HumanMessage)][-1]
    assert nudge.text.startswith(
        "These claims are still waiting and within the cap: CLM-1001."
    )
    assert set(statuses(client).values()) == {"decided"}


def test_the_check_stops_after_two_nudges(client, three_waiting):
    stub = StubModel(replies=[summary("No."), summary("No."), summary("Still no.")])
    assert harness.work_queue(3, stub) == "Still no."
    assert len(stub.prompts) == 3


def test_a_failing_queue_agent_still_finishes_the_run(client, three_waiting):
    stub = StubModel(replies=[*refer("CLM-1001"), *DOWN])
    assert harness.work_queue(3, stub) == "The run stopped: The provider is down"
    run = current_run(client)
    assert run["summary"] == "The run stopped: The provider is down"
    assert run["finished_at"] is not None
    assert statuses(client)["CLM-1001"] == "decided"


def test_command_line(monkeypatch, capsys):
    caps = []
    monkeypatch.setattr(cli, "work_queue", lambda cap: caps.append(cap) or "Summary")
    cli.main([])
    cli.main(["--cap", "5"])
    assert caps == [None, 5]
    assert capsys.readouterr().out == "Summary\nSummary\n"
    with pytest.raises(SystemExit):
        cli.main(["--cap", "0"])
    assert "--cap must be at least 1" in capsys.readouterr().err
