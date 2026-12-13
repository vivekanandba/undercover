import runpy
from pathlib import Path

from fastapi.testclient import TestClient

from backend.db import db_path
from backend.main import app

client = TestClient(app)


def test_queue_in_order_all_waiting():
    claims = client.get("/api/claims").json()
    assert len(claims) == 25
    assert claims[0]["claim_id"] == "CLM-1001"
    assert claims[-1]["claim_id"] == "CLM-1025"
    assert {c["status"] for c in claims} == {"waiting"}
    assert claims[0]["customer_name"] == "Maya Patel"
    assert claims[0]["decision"] is None


def test_get_claim():
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["amount_claimed"] == 420.0
    assert claim["story"].startswith("My flight home from Rome")
    assert len(claim["items"]) == 3
    assert claim["documents"]
    assert claim["status"] == "waiting"
    assert claim["decision"] is None
    assert claim["payment"] is None


def test_records():
    assert client.get("/api/policies/POL-2001").json()["plan"] == "premium"
    customer = client.get("/api/customers/CUS-3001").json()
    assert customer["previous_claims"][0]["claim_id"] == "CLM-0412"
    assert client.get("/api/plans/premium").json()["deductible"] == 50.0
    assert len(client.get("/api/handlers").json()) == 3
    assert client.get("/api/company").json()["payout_approval_limit"] == 1000.0


def test_policy_wording():
    text = client.get("/api/policy-wording").json()["text"]
    assert "## 10. How we work out your payment" in text


def test_unknown_ids_are_404():
    assert client.get("/api/claims/CLM-9999").status_code == 404
    assert client.get("/api/policies/POL-9999").status_code == 404


def test_seeds_on_first_start(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "fresh.db"))
    with TestClient(app) as fresh:
        assert len(fresh.get("/api/claims").json()) == 25
    assert db_path().exists()


def test_seed_command(capsys):
    runpy.run_module("backend.seed", run_name="__main__")
    assert capsys.readouterr().out == "Seeded 25 claims\n"


def test_backend_never_reads_evals_or_security():
    for source in Path("backend").rglob("*.py"):
        if "tests" not in source.parts:
            text = source.read_text(encoding="utf-8")
            assert "evals" not in text
            assert "security" not in text


def test_every_operation_has_id_and_one_line_docstring():
    for path in app.openapi()["paths"].values():
        for operation in path.values():
            assert operation["operationId"]
            assert operation["description"]
            assert "\n" not in operation["description"]


def test_instructions():
    text = client.get("/api/instructions").json()["text"]
    assert text.startswith("You are the UnderCover Agent.")
