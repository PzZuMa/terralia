def test_health(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "Terralia"
    assert body["environment"] == "test"


def test_api_root(client):
    response = client.get("/api")

    assert response.status_code == 200
    assert response.json()["app"] == "Terralia"


def test_me_requires_authentication(client):
    response = client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
