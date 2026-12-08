import logging

from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.exceptions import ApplicationError, ExternalServiceError, api_exception_handler


class _FakeView:
    """Stand-in for the DRF view the handler receives in its context."""


def _handle(exc: Exception):
    return api_exception_handler(exc, {"view": _FakeView()})


def test_external_service_error_maps_to_502_with_its_message():
    response = _handle(ExternalServiceError("Weather provider timed out."))

    assert response.status_code == status.HTTP_502_BAD_GATEWAY
    assert response.data == {
        "error": {"code": "external_service_error", "message": "Weather provider timed out."}
    }


def test_application_error_falls_back_to_default_message():
    response = _handle(ExternalServiceError())

    assert response.data["error"]["message"] == ExternalServiceError.default_message


def test_custom_application_error_controls_its_own_status():
    class RouteNotFoundError(ApplicationError):
        status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
        code = "route_not_found"

    response = _handle(RouteNotFoundError("No drivable route."))

    assert response.status_code == 422
    assert response.data["error"]["code"] == "route_not_found"


def test_validation_error_exposes_field_details():
    response = _handle(ValidationError({"origin": ["This field is required."]}))

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    error = response.data["error"]
    assert error["code"] == "validation_error"
    assert error["details"] == {"origin": ["This field is required."]}


def test_drf_api_exception_is_normalised_into_the_envelope():
    response = _handle(NotFound("No such thing."))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.data == {"error": {"code": "not_found", "message": "No such thing."}}


def test_unhandled_exception_returns_generic_500_and_logs_the_cause(caplog):
    with caplog.at_level(logging.ERROR, logger="apps.core.exceptions"):
        response = _handle(RuntimeError("database password is hunter2"))

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response.data == {"error": {"code": "internal_error", "message": "An unexpected error occurred."}}
    assert "hunter2" not in str(response.data)  # nothing internal leaks to the client...
    assert "hunter2" in caplog.text  # ...but operators can still see the cause in the logs
