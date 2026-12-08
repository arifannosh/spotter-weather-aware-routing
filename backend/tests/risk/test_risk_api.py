import json

import pytest

URL = "/api/risk/calculate/"


def cp(checkpoint_id, distance, wind=5.0, rain=0.0, snow=0.0):
    return {
        "checkpoint_id": checkpoint_id,
        "distance_from_origin_miles": distance,
        "wind_mph": wind,
        "rain_inches_per_hour": rain,
        "snow_inches_per_hour": snow,
    }


def unavailable(checkpoint_id, distance):
    return cp(checkpoint_id, distance, wind=None, rain=None, snow=None)


def route(route_id="route-1", checkpoints=None, duration=18_000):
    return {
        "route_id": route_id,
        "duration_seconds": duration,
        "checkpoints": checkpoints if checkpoints is not None else [cp("a", 25), cp("b", 50), cp("c", 75), cp("d", 100)],
    }


def body(**overrides):
    payload = {"load_weight_lb": 35_000, "routes": [route()]}
    payload.update(overrides)
    return payload


def post(client, payload):
    return client.post(URL, data=json.dumps(payload), content_type="application/json")


# --- Success contract ----------------------------------------------------------------------------------------------


def test_returns_risk_per_checkpoint_and_a_summary_per_route(client):
    payload = body(routes=[route(checkpoints=[cp("a", 25), cp("b", 50, wind=40, rain=0.12), cp("c", 75, snow=2.5), cp("d", 100)])])

    response = post(client, payload)

    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"load_weight_lb", "routes"} and data["load_weight_lb"] == 35_000
    (route_data,) = data["routes"]
    assert set(route_data) == {"route_id", "summary", "checkpoints"}

    a, b, c, d = route_data["checkpoints"]
    assert a["level"] == {"key": "low", "label": "Low", "score": 1}
    assert b["level"] == {"key": "high", "label": "High", "score": 3}
    assert c["level"] == {"key": "severe", "label": "Severe", "score": 4}
    assert c["governing_hazards"] == ["snow"]
    assert [h["hazard"] for h in b["hazards"]] == ["wind", "rain", "snow"]
    assert [h["level"]["key"] for h in b["hazards"]] == ["high", "moderate", "low"]  # each hazard kept
    assert b["explanation"].startswith("High risk: wind 40 mph is High")
    assert (b["represented_from_miles"], b["represented_to_miles"]) == (37.5, 62.5)
    assert {"checkpoint_id", "distance_from_origin_miles", "assessed"} <= set(b)


def test_the_route_summary_reports_miles_at_every_level_and_the_average(client):
    checkpoints = [cp("a", 25), cp("b", 50, wind=30), cp("c", 75, wind=47), cp("d", 100, wind=40)]
    # 20,000 lb is under both load limits (30,000 and 40,000), so no load rule changes any level.
    payload = body(load_weight_lb=20_000, routes=[route(checkpoints=checkpoints)])

    summary = post(client, payload).json()["routes"][0]["summary"]

    assert summary == {
        "route_id": "route-1",
        "total_distance_miles": 100.0,
        "duration_seconds": 18_000.0,
        "low_miles": 37.5,
        "moderate_miles": 25.0,
        "high_miles": 12.5,
        "severe_miles": 25.0,
        "no_travel_miles": 0.0,
        "unknown_miles": 0.0,
        "assessed_miles": 100.0,
        "average_risk": 2.25,
        "highest_level": {"key": "severe", "label": "Severe", "score": 4},
        "weather_complete": True,
        "contains_no_travel": False,
    }


def test_several_routes_are_scored_independently_in_request_order(client):
    calm = route("route-1", [cp("r1-a", 50), cp("r1-b", 100)])
    stormy = route("route-2", [cp("r2-a", 50, wind=60), cp("r2-b", 100)])

    data = post(client, body(routes=[calm, stormy])).json()

    assert [r["route_id"] for r in data["routes"]] == ["route-1", "route-2"]
    assert [r["summary"]["contains_no_travel"] for r in data["routes"]] == [False, True]


def test_load_weight_changes_the_result(client):
    checkpoints = [cp("a", 50, wind=40), cp("b", 100, wind=50)]

    light = post(client, body(load_weight_lb=20_000, routes=[route(checkpoints=checkpoints)])).json()["routes"][0]
    medium = post(client, body(load_weight_lb=35_000, routes=[route(checkpoints=checkpoints)])).json()["routes"][0]
    heavy = post(client, body(load_weight_lb=41_000, routes=[route(checkpoints=checkpoints)])).json()["routes"][0]

    assert [c["level"]["key"] for c in light["checkpoints"]] == ["high", "severe"]
    assert [c["level"]["key"] for c in medium["checkpoints"]] == ["high", "no_travel"]
    assert [c["level"]["key"] for c in heavy["checkpoints"]] == ["severe", "no_travel"]
    wind = heavy["checkpoints"][0]["hazards"][0]
    assert wind["weather_level"]["key"] == "high" and wind["level"]["key"] == "severe"
    assert wind["load_rule"] == {
        "id": "wind_35_44_over_40000_lb",
        "description": "wind of 35 to 44 mph is Severe for a load over 40,000 lb",
    }
    assert light["checkpoints"][0]["hazards"][0]["load_rule"] is None


def test_unavailable_weather_is_reported_as_unknown_not_low(client):
    data = post(client, body(routes=[route(checkpoints=[cp("a", 25), unavailable("b", 50), cp("c", 75)])])).json()
    route_data = data["routes"][0]

    missing = route_data["checkpoints"][1]
    assert missing["assessed"] is False and missing["level"] is None and missing["hazards"] == []
    assert "not assessed" in missing["explanation"]
    assert route_data["summary"]["unknown_miles"] == 25.0
    assert route_data["summary"]["weather_complete"] is False
    assert route_data["summary"]["low_miles"] == 50.0


def test_a_route_with_no_forecast_at_all_has_no_average(client):
    summary = post(client, body(routes=[route(checkpoints=[unavailable("a", 25), unavailable("b", 50)])])).json()["routes"][0]["summary"]

    assert summary["average_risk"] is None and summary["highest_level"] is None
    assert summary["unknown_miles"] == 50.0 and summary["assessed_miles"] == 0.0


def test_an_empty_truck_is_accepted(client):
    assert post(client, body(load_weight_lb=0)).status_code == 200


def test_no_outside_service_is_needed(client, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("the risk endpoint must not make outside calls")

    monkeypatch.setattr("httpx.Client.send", forbidden)

    assert post(client, body()).status_code == 200


# --- Validation ----------------------------------------------------------------------------------------------------------


def invalid_cases():
    good = cp("a", 25)
    return {
        "no-load": ({"routes": [route()]}, "load_weight_lb"),
        "negative-load": (body(load_weight_lb=-1), "load_weight_lb"),
        "absurd-load": (body(load_weight_lb=200_001), "load_weight_lb"),
        "text-load": (body(load_weight_lb="heavy"), "load_weight_lb"),
        "null-load": (body(load_weight_lb=None), "load_weight_lb"),
        "no-routes": ({"load_weight_lb": 1000}, "routes"),
        "empty-routes": (body(routes=[]), "routes"),
        "too-many-routes": (body(routes=[route(f"r{i}") for i in range(11)]), "routes"),
        "duplicate-route-ids": (body(routes=[route("x"), route("x")]), "routes"),
        "no-checkpoints": (body(routes=[route(checkpoints=[])]), "routes"),
        "duplicate-checkpoint-ids": (body(routes=[route(checkpoints=[good, cp("a", 50)])]), "routes"),
        "non-increasing-distance": (body(routes=[route(checkpoints=[cp("a", 50), cp("b", 25)])]), "routes"),
        "equal-distance": (body(routes=[route(checkpoints=[cp("a", 25), cp("b", 25)])]), "routes"),
        "zero-first-distance": (body(routes=[route(checkpoints=[cp("a", 0), cp("b", 25)])]), "routes"),
        "negative-wind": (body(routes=[route(checkpoints=[cp("a", 25, wind=-1)])]), "routes"),
        "negative-rain": (body(routes=[route(checkpoints=[cp("a", 25, rain=-0.1)])]), "routes"),
        "negative-snow": (body(routes=[route(checkpoints=[cp("a", 25, snow=-0.1)])]), "routes"),
        "text-wind": (body(routes=[route(checkpoints=[cp("a", 25, wind="gale")])]), "routes"),
        "some-weather-missing": (body(routes=[route(checkpoints=[cp("a", 25, wind=None)])]), "routes"),
        "weather-key-absent": (body(routes=[route(checkpoints=[{"checkpoint_id": "a", "distance_from_origin_miles": 25}])]), "routes"),
        "negative-duration": (body(routes=[route(duration=-5)]), "routes"),
    }


@pytest.mark.parametrize("case", list(invalid_cases()))
def test_invalid_input_is_a_400_with_details(client, case):
    payload, field = invalid_cases()[case]

    response = post(client, payload)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert field in error["details"]


def test_non_finite_numbers_are_rejected(client):
    raw = '{"load_weight_lb": 1000, "routes": [{"route_id": "r", "duration_seconds": 1, "checkpoints": [{"checkpoint_id": "a", "distance_from_origin_miles": 5, "wind_mph": NaN, "rain_inches_per_hour": 0, "snow_inches_per_hour": 0}]}]}'

    assert client.post(URL, data=raw, content_type="application/json").status_code == 400


def test_the_maximum_load_weight_is_accepted(client):
    assert post(client, body(load_weight_lb=200_000)).status_code == 200


def test_the_partial_weather_message_explains_what_to_send(client):
    response = post(client, body(routes=[route(checkpoints=[cp("a", 25, wind=None)])]))

    assert "all three to null" in json.dumps(response.json()["error"]["details"])


def test_non_json_bodies_are_rejected(client):
    response = client.post(URL, data="x=1", content_type="application/x-www-form-urlencoded")

    assert response.status_code == 415


def test_get_is_not_allowed(client):
    assert client.get(URL).status_code == 405
