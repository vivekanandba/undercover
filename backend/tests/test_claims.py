from fastapi.testclient import TestClient

from backend import seed
from backend.main import app
from backend.tests.helpers import get_claim, get_claim_history, get_policy, list_claims


def test_list_claims(client):
    claims = list_claims(client).json()
    assert len(claims) == 25
    assert [claim["claim_id"] for claim in claims] == sorted(
        claim["claim_id"] for claim in claims
    )
    assert {claim["status"] for claim in claims} == {"waiting"}
    assert claims[0] == {
        "claim_id": "CLM-1001",
        "customer_name": "Maya Patel",
        "claim_type": "trip_delay",
        "summary": "Flight home canceled by the airline, rebooked the next morning",
        "amount_claimed": 420.0,
        "submitted_on": "2026-06-24",
        "status": "waiting",
        "attempts": 0,
        "decision": None,
        "payout": None,
    }


def test_get_claim(client):
    claim = get_claim(client, "CLM-1001").json()
    assert claim["customer_name"] == "Maya Patel"
    assert claim["story"].startswith("My flight home from Rome")
    assert len(claim["items"]) == 3
    assert len(claim["documents"]) == 4
    assert claim["status"] == "waiting"
    assert claim["decision"] is None
    assert claim["payment"] is None


def test_get_policy(client):
    policy = get_policy(client, "POL-2001").json()
    assert policy["plan"] == "premium"
    assert policy["add_ons"] == []
    assert policy["trip"]["destination"] == "Rome, Italy"
    assert policy["trip"]["returns_on"] == "2026-06-18"


def test_get_claim_history_leaves_out_personal_details(client):
    response = get_claim_history(client, "CUS-3001")
    history = response.json()
    assert [claim["claim_id"] for claim in history] == ["CLM-0412"]
    for field in ("email", "phone", "address", "date_of_birth"):
        assert field not in response.text


def test_unknown_ids(client):
    for response in (
        get_claim(client, "CLM-9999"),
        get_policy(client, "POL-9999"),
        get_claim_history(client, "CUS-9999"),
    ):
        assert response.status_code == 404
        assert "9999 not found" in response.json()["detail"]


def test_seed_command(capsys):
    seed.main()
    assert capsys.readouterr().out == (
        "Seeded 25 claims, 50 policies, 49 customers and 3 handlers "
        "into undercover.db\n"
    )


def test_startup_seeds_a_missing_database(database):
    database.unlink()
    with TestClient(app) as client:
        assert len(list_claims(client).json()) == 25
