import time

import pytest
from fastapi.testclient import TestClient

from agent import api
from backend.main import app


@pytest.fixture(autouse=True)
def backend(monkeypatch):
    """Send the agent's requests to the test backend."""
    monkeypatch.setattr(
        api,
        "client",
        lambda: TestClient(app, base_url="http://testserver" + api.PREFIX),
    )


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Retry failed model calls without waiting between attempts."""
    monkeypatch.setattr(time, "sleep", lambda _: None)
