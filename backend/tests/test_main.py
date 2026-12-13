from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_root_endpoint():
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "message": "Welcome to the Swift Logistics",
        "status": "running"
    }

def test_health_endpont():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"