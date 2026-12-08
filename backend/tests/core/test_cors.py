import pytest

ALLOWED_ORIGIN = "http://localhost:5173"
OTHER_ORIGIN = "https://evil.example.com"


@pytest.fixture(autouse=True)
def _restrict_cors_to_dev_origin(settings):
    """Pin the allow-list so these tests do not depend on the environment."""
    settings.CORS_ALLOWED_ORIGINS = [ALLOWED_ORIGIN]


def test_allowed_origin_receives_cors_header(client):
    response = client.get("/api/health/", headers={"Origin": ALLOWED_ORIGIN})

    assert response.headers["Access-Control-Allow-Origin"] == ALLOWED_ORIGIN


def test_unknown_origin_receives_no_cors_header(client):
    response = client.get("/api/health/", headers={"Origin": OTHER_ORIGIN})

    assert response.status_code == 200  # the request itself is fine; the browser enforces CORS
    assert "Access-Control-Allow-Origin" not in response.headers


def test_preflight_request_is_answered_for_allowed_origin(client):
    response = client.options(
        "/api/health/",
        headers={"Origin": ALLOWED_ORIGIN, "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == ALLOWED_ORIGIN
    assert "GET" in response.headers["Access-Control-Allow-Methods"]


def test_preflight_only_allows_the_headers_the_frontend_needs(client):
    response = client.options(
        "/api/health/",
        headers={"Origin": ALLOWED_ORIGIN, "Access-Control-Request-Method": "POST"},
    )

    allowed = response.headers["Access-Control-Allow-Headers"].split(", ")
    assert sorted(allowed) == ["accept", "content-type"]


def test_cors_is_not_applied_outside_the_api_prefix(client):
    response = client.get("/not-the-api/", headers={"Origin": ALLOWED_ORIGIN})

    assert response.status_code == 404
    assert "Access-Control-Allow-Origin" not in response.headers
