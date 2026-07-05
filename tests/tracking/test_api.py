import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch
from backend.server import app

client = TestClient(app)

def test_health_check_connected():
    with patch("backend.server.get_db") as mock_get_db:
        mock_db = AsyncMock()
        mock_db.command.return_value = {"ok": 1.0}
        mock_get_db.return_value = mock_db
        
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["database"] == "connected"
        assert data["service"] == "healthy"
        assert data["version"] == "1.0"

def test_health_check_disconnected():
    with patch("backend.server.get_db") as mock_get_db:
        mock_get_db.side_effect = Exception("Connection Refused")
        
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["database"] == "disconnected"
        assert data["service"] == "healthy"

@patch("api.router.project_service.create_project")
def test_create_project(mock_create):
    mock_create.return_value = {
        "_id": "p-123",
        "name": "Test Project",
        "description": "Desc",
        "status": "active",
        "created_at": "2026-07-02T10:00:00Z",
        "updated_at": "2026-07-02T10:00:00Z",
        "metadata": {}
    }
    
    response = client.post(
        "/api/v1/projects",
        json={"name": "Test Project", "description": "Desc"}
    )
    assert response.status_code == 201
    assert response.json()["name"] == "Test Project"
    assert response.json()["_id"] == "p-123"

@patch("api.router.project_service.list_projects")
def test_list_projects(mock_list):
    mock_list.return_value = [
        {"_id": "p-123", "name": "Project 1", "status": "active"},
        {"_id": "p-456", "name": "Project 2", "status": "active"}
    ]
    
    response = client.get("/api/v1/projects")
    assert response.status_code == 200
    assert len(response.json()) == 2
    assert response.json()[0]["name"] == "Project 1"
