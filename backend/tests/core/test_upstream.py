import logging

import httpx
import pytest

from apps.core.exceptions import (
    ExternalServiceError,
    UpstreamRateLimitError,
    UpstreamTimeoutError,
)
from apps.core.upstream import UpstreamClient, error_summary

SECRET = "SECRET-KEY-VALUE-123"
URL_WITH_SECRET = f"https://provider.test/api?address=x&key={SECRET}"


def make_client(handler) -> UpstreamClient:
    return UpstreamClient(
        "Test Provider",
        timeout_seconds=5,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_success_returns_the_response():
    client = make_client(lambda request: httpx.Response(200, json={"ok": True}))

    response = client.request("GET", URL_WITH_SECRET)

    assert client.parse_json(response) == {"ok": True}


def test_timeout_becomes_upstream_timeout_error():
    def handler(request):
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(UpstreamTimeoutError) as caught:
        make_client(handler).request("GET", URL_WITH_SECRET)

    assert caught.value.status_code == 504


def test_connection_failure_becomes_external_service_error():
    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(ExternalServiceError):
        make_client(handler).request("GET", URL_WITH_SECRET)


def test_http_429_becomes_rate_limit_error():
    with pytest.raises(UpstreamRateLimitError) as caught:
        make_client(lambda request: httpx.Response(429)).request("GET", URL_WITH_SECRET)

    assert caught.value.status_code == 503


@pytest.mark.parametrize("status", [500, 502, 503])
def test_server_errors_become_external_service_error(status):
    with pytest.raises(ExternalServiceError):
        make_client(lambda request: httpx.Response(status)).request("GET", URL_WITH_SECRET)


def test_client_errors_raise_by_default_but_can_be_inspected_by_the_caller():
    client = make_client(lambda request: httpx.Response(400, json={"error": True, "reason": "bad latitude"}))

    with pytest.raises(ExternalServiceError):
        client.request("GET", URL_WITH_SECRET)

    response = client.request("GET", URL_WITH_SECRET, raise_for_client_error=False)
    assert response.status_code == 400


def test_invalid_json_body_becomes_external_service_error():
    client = make_client(lambda request: httpx.Response(200, content=b"<html>not json</html>"))

    with pytest.raises(ExternalServiceError):
        client.parse_json(client.request("GET", URL_WITH_SECRET))


@pytest.mark.parametrize(
    "handler",
    [
        lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("t", request=request)),
        lambda request: (_ for _ in ()).throw(httpx.ConnectError("c", request=request)),
        lambda request: httpx.Response(500, json={"error": {"message": "internal"}}),
        lambda request: httpx.Response(429),
        lambda request: httpx.Response(403, json={"error": {"status": "PERMISSION_DENIED", "message": "denied"}}),
    ],
    ids=["timeout", "connect", "http500", "http429", "http403"],
)
def test_neither_logs_nor_error_messages_ever_contain_the_url_or_key(handler, caplog):
    with caplog.at_level(logging.DEBUG), pytest.raises(ExternalServiceError) as caught:
        make_client(handler).request("GET", URL_WITH_SECRET)

    assert SECRET not in caplog.text
    assert "provider.test" not in caplog.text
    assert SECRET not in str(caught.value)
    assert SECRET not in caught.value.message


def test_error_summary_reads_google_and_open_meteo_shapes():
    google = httpx.Response(403, json={"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "API key invalid"}})
    open_meteo = httpx.Response(400, json={"error": True, "reason": "Latitude must be in range of -90 to 90"})

    assert error_summary(google) == "PERMISSION_DENIED API key invalid"
    assert error_summary(open_meteo) == "Latitude must be in range of -90 to 90"


def test_error_summary_tolerates_garbage_and_truncates_long_text():
    assert error_summary(httpx.Response(500, content=b"not json")) == ""
    assert error_summary(httpx.Response(500, json=["a", "list"])) == ""
    long_reason = httpx.Response(400, json={"error": True, "reason": "x" * 1000})
    assert len(error_summary(long_reason)) == 200
