def test_health_includes_database_connectivity(client) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "VulnMate AI API",
        "database": {"status": "ok"},
    }
