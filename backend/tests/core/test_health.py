from django.urls import reverse

from apps.core.services import SERVICE_NAME, get_health_report


def test_health_report_service_returns_ok():
    report = get_health_report()

    assert report.status == "ok"
    assert report.service == SERVICE_NAME


def test_health_endpoint_returns_ok_json(client):
    response = client.get(reverse("health"))

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response.json() == {"status": "ok", "service": SERVICE_NAME}


def test_health_endpoint_is_mounted_under_api_prefix():
    assert reverse("health") == "/api/health/"


def test_health_endpoint_rejects_non_get_with_error_envelope(client):
    response = client.post(reverse("health"))

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert "GET" in response.headers["Allow"]
