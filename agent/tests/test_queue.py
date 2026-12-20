from agent import __main__ as cli
from agent import queue


def test_work_queue_works_each_waiting_claim(monkeypatch, capsys, client):
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "t"})
    worked = []
    monkeypatch.setattr(
        queue, "work_claim", lambda claim_id: worked.append(claim_id) or claim_id
    )
    cli.main([])
    assert len(worked) == 24
    assert "CLM-1001" not in worked
    assert capsys.readouterr().out.splitlines() == worked
