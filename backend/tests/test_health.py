from backend.tests.helpers import health


def test_health(client):
    response = health(client)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
