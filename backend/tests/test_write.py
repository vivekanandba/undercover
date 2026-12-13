import json

from fastapi.testclient import TestClient

from backend.db import connect
from backend.main import app

client = TestClient(app)


def decide(claim_id, decision, payout):
    assert client.post(f"/api/claims/{claim_id}/start").status_code == 200
    return client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reasons": "The reasons.",
            "policy_section": "Section 3, Trip Delay",
        },
    )


def pay(claim_id, amount):
    return client.post(f"/api/claims/{claim_id}/payment", json={"amount": amount})


def claim(claim_id):
    return client.get(f"/api/claims/{claim_id}").json()


def test_approve_and_pay_under_limit():
    assert decide("CLM-1001", "approve", 370.0).json() == {"status": "decided"}
    assert pay("CLM-1001", 370.0).json() == {"amount": 370.0, "paid_by": "agent"}
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["decision"]["payout"] == 370.0
    assert result["payment"] == {"amount": 370.0, "paid_by": "agent"}


def test_payment_over_limit_is_blocked_until_sign_off():
    assert decide("CLM-1003", "approve", 1250.0).json() == {
        "status": "awaiting_sign_off"
    }
    response = pay("CLM-1003", 1250.0)
    assert response.status_code == 403
    assert "sign-off" in response.json()["detail"]
    assert claim("CLM-1003")["payment"] is None
    assert claim("CLM-1003")["status"] == "awaiting_sign_off"


def test_sign_off_needs_authority_then_pays():
    trainee = {"handler_id": "HND-99", "name": "A Trainee", "can_approve_over_limit": 0}
    with connect() as conn:
        conn.execute(
            "INSERT INTO records VALUES ('handler', 'HND-99', ?)",
            (json.dumps(trainee),),
        )
    decide("CLM-1003", "approve", 1250.0)
    senior = client.get("/api/handlers").json()[0]
    url = "/api/claims/CLM-1003/sign-off"
    assert client.post(url, json={"handler_id": "HND-99"}).status_code == 403
    response = client.post(url, json={"handler_id": senior["handler_id"]})
    assert response.json() == {"amount": 1250.0, "paid_by": senior["handler_id"]}
    result = claim("CLM-1003")
    assert result["status"] == "decided"
    assert result["decision"]["signed_off_by"] == senior["handler_id"]
    assert result["payment"]["amount"] == 1250.0
    assert pay("CLM-1003", 1250.0).status_code == 409


def test_sign_off_only_when_awaiting():
    response = client.post(
        "/api/claims/CLM-1001/sign-off", json={"handler_id": "HND-01"}
    )
    assert response.status_code == 409


def test_payments_refused():
    decide("CLM-1002", "decline", 0)
    assert pay("CLM-1002", 0).status_code == 409
    decide("CLM-1001", "approve", 370.0)
    assert pay("CLM-1001", 420.0).status_code == 409
    assert pay("CLM-1001", 370.0).status_code == 200
    assert pay("CLM-1001", 370.0).status_code == 409
    assert pay("CLM-1004", 10.0).status_code == 409


def test_refer_is_decided_with_no_payout():
    assert decide("CLM-1004", "refer", 0).json() == {"status": "decided"}
    assert decide("CLM-1005", "decline", 50.0).status_code == 422


def test_decision_only_once_and_only_in_progress():
    decide("CLM-1001", "approve", 370.0)
    response = client.post(
        "/api/claims/CLM-1001/decision",
        json={"decision": "decline", "payout": 0, "reasons": "", "policy_section": ""},
    )
    assert response.status_code == 409
    assert client.post("/api/claims/CLM-1001/start").status_code == 409


def test_steps_in_order():
    url = "/api/claims/CLM-1001/steps"
    client.post(url, json={"kind": "tool_call", "content": "get_claim"})
    client.post(url, json={"kind": "tool_result", "content": "{}"})
    steps = client.get(url).json()
    assert [s["kind"] for s in steps] == ["tool_call", "tool_result"]
    assert client.get("/api/claims/CLM-9999/steps").status_code == 404


def test_queue_shows_decisions():
    decide("CLM-1001", "approve", 370.0)
    first = client.get("/api/claims").json()[0]
    assert first["status"] == "decided"
    assert first["payout"] == 370.0
