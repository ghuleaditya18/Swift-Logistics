from fastapi.testclient import TestClient

import app.main as main


client = TestClient(main.app)


def test_root_endpoint():

    response = client.get("/")

    assert response.status_code == 200

    assert response.json() == {
        "message": "Welcome to the Swift Logistics",
        "status": "running",
    }


def test_health_endpoint(monkeypatch):

    async def mock_database_connection():
        return True

    monkeypatch.setattr(
        main,
        "verify_database_connection",
        mock_database_connection,
    )

    response = client.get("/health")

    assert response.status_code == 200

    assert response.json()["status"] == "healthy"

    assert response.json()["database"] == "connected"


def test_health_endpoint_when_database_is_unavailable(monkeypatch):

    async def mock_database_failure():
        raise Exception("Database unavailable")

    monkeypatch.setattr(
        main,
        "verify_database_connection",
        mock_database_failure,
    )

    response = client.get("/health")

    assert response.status_code == 503