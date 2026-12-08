# API reference

Every endpoint of the Django API, with its request and response fields. The base URL is `http://localhost:8000` in development. For how each value is computed see [methodology.md](methodology.md); for the reasoning behind the design see [ARCHITECTURE.md](ARCHITECTURE.md).

| Method | Path           | Description                                                         |
| ------ | -------------- | ------------------------------------------------------------------- |
| GET    | `/api/health/` | Liveness check. Returns `{"status": "ok", "service": "<name>"}`     |
| POST   | `/api/routes/alternatives/` | Up to three driving routes with weather checkpoints and arrival times |
| POST   | `/api/weather/checkpoints/` | Wind, rain and snow forecast at each checkpoint's arrival time |
| POST   | `/api/risk/calculate/` | Risk level per checkpoint and risk miles per route, from weather values you supply (no outside calls) |
| POST   | `/api/routes/recommend/` | The whole analysis in one call: routes, weather at arrival, risk and a recommendation |
| POST   | `/api/routes/forecast-timeline/` | The analysed routes re-assessed for every departure 0 to 48 hours later (weather only, no Google call) |

**`POST /api/routes/alternatives/`** request (JSON):

| Field | Type | Notes |
| --- | --- | --- |
| `origin`, `destination` | string | Free-text addresses, 1 to 200 characters |
| `departure_time` | ISO 8601 datetime | Include an offset, e.g. `...Z`. At most 5 minutes in the past and 16 days ahead |
| `checkpoint_interval_miles` | `10`, `25` or `50` | Optional, default `25` |

The response contains `origin`, `destination` (resolved address, coordinates, `partial_match`),
`departure_time`, `returned_route_count`, `notices` (for example when the routing provider returns fewer than three
routes) and `routes`. Each route has `route_id`, `name`, `summary`, `distance_miles`, `duration_seconds`,
`arrival_time`, `eta_method`, `encoded_polyline`, `legs` and `checkpoints`. Each checkpoint has
`checkpoint_id`, `route_id`, `latitude`, `longitude`, `distance_from_origin_miles`,
`distance_to_next_miles` and `arrival_time`. How these are computed: [methodology](methodology.md).

Errors: `400` invalid input, `422` address not found or no drivable route, `502`/`504`/`503`
provider failure, timeout or rate limit, `503` server key not configured.

**`POST /api/weather/checkpoints/`** takes checkpoints (typically the `checkpoint_id`, coordinates and
`arrival_time` from the routes response) and returns the forecast for the moment the truck is
expected to be there, not for the moment of the request.

```json
{
  "checkpoints": [
    { "checkpoint_id": "route-1-cp-1", "latitude": 41.8781, "longitude": -87.6298, "arrival_time": "2026-12-08T14:10:00Z" }
  ]
}
```

| Request field | Notes |
| --- | --- |
| `checkpoints` | 1 to 600 items. `checkpoint_id` must be unique within the request (max 100 characters) |
| `latitude`, `longitude` | Finite numbers in range (-90 to 90, -180 to 180) |
| `arrival_time` | ISO 8601. Send an offset; a value without one is read as UTC. Any offset is accepted and compared as an instant |

The response has `source` (Open-Meteo name, URL and CC BY 4.0 licence, which the UI must display),
`available_count`, `unavailable_count` and `checkpoints`, in request order. Each checkpoint has
`checkpoint_id`, `arrival_time`, `status` (`available` or `unavailable`), `forecast_time` (the hourly
timestamp used), `wind_mph`, `rain_inches_per_hour`, `snow_inches_per_hour` and `unavailable_reason`.
When `status` is `unavailable` all weather values are `null` and `unavailable_reason` is
`beyond_forecast_horizon`, `before_forecast_window` or `missing_data`. Unavailable checkpoints still
return `200`; values are never estimated. Provider failures return `504` (timeout), `503` (rate limit)
or `502` (other). Method and unit rules: [methodology](methodology.md).

**`POST /api/routes/recommend/`** takes the same fields as `/api/routes/alternatives/` plus
`load_weight_lb` (number, 0 to 200,000, **required**: it changes the safety rules, so it is never
defaulted). It plans up to three routes, gets the forecast at every checkpoint's arrival time, scores
the risk, and recommends a route. The response is the routes response with these additions:

| Where | Field | Meaning |
| --- | --- | --- |
| each checkpoint | `weather` | The weather values (same fields as the weather endpoint) |
| each checkpoint | `risk` | `level`, every hazard's own level (`hazards`), the hazard(s) behind the level (`governing_hazards`), a plain-language `explanation`, and the stretch of road it stands for (`represented_from_miles` to `represented_to_miles`) |
| each route | `risk_summary` | `low_miles`, `moderate_miles`, `high_miles`, `severe_miles`, `no_travel_miles`, `unknown_miles`, `average_risk` (1 to 5), `total_distance_miles`, `duration_seconds`, `weather_complete`, `contains_no_travel` |
| each route | `verdict` | `status` (`recommended`, `alternative`, `unsafe`, `not_assessed`), `rank` and the `reason` |
| top level | `recommendation` | `status` (`recommended`, `no_safe_route`, `weather_unavailable`), `recommended_route_id` (null when nothing is recommended), `message`, `deciding_factor`, `caveats` |
| top level | `weather` | `source` (Open-Meteo credit to display), `available_count`, `unavailable_count` |
| top level | `risk_scales` | For `wind`, `rain` and `snow`: the `unit` and, per level key, the weather range in words (for example `"high": "35 to 44 mph"`). These are the thresholds before any load rule, and they are what the heatmap legend shows |

A risk level is always the object `{"key": "no_travel", "label": "No Travel", "score": 5}`.

**`POST /api/routes/forecast-timeline/`** answers the whole forecast slider in one request, so moving
the slider never waits on the network. The server keeps nothing between requests, so the client sends
back the routes it already has (the checkpoints from `/api/routes/recommend/`), with the load.

| Request field | Notes |
| --- | --- |
| `load_weight_lb` | Number, 0 to 200,000, **required** (it changes the safety rules) |
| `max_offset_hours` | Integer 0 to 48, optional, default 48. The response has one step per whole hour from 0 up to this |
| `routes` | 1 to 5 routes: `route_id` (unique), `name`, `duration_seconds`, `arrival_time` and `checkpoints` |
| `checkpoints` | Each has `checkpoint_id` (unique across all routes), `latitude`, `longitude`, `distance_from_origin_miles` (above 0 and strictly increasing) and `arrival_time` (never decreasing). **At most 300 across all routes** |

Every checkpoint is re-assessed as if the truck left `offset_hours` later: its arrival time moves by
that many hours, and the forecast, risk, route summaries, verdicts and recommendation are all worked out
again with the same rules as `/api/routes/recommend/` (the same code, not a copy). The response has
`load_weight_lb`, `weather.source`, `travel_times_note` (what is not modelled, below) and `steps`. Each
step has `offset_hours`, `routes` (each with `route_id`, `arrival_time`, `risk_summary`, `verdict` and
`checkpoints` holding `checkpoint_id`, `arrival_time`, `weather` and `risk`) and `recommendation`. A
step whose hour has no forecast is the same envelope with `weather.status` `unavailable`, never a made-up
value. Route shapes, distances and travel times are **not** repeated or re-queried: durations stay as
planned, and `travel_times_note` says that traffic at another hour is not modelled.

All weather for all steps comes from one batched Open-Meteo call (no Google call at all), and the response
is gzip-compressed. Measured with made-up weather values, only to size the payload: three routes of
1,000 miles at the 25 mile interval (120 checkpoints) are about 6 MB as JSON and 0.3 MB on the wire; the
300 checkpoint limit is about 16 MB and 0.7 MB. Errors use the same envelope as the other endpoints:
`400 validation_error` (including more than 300 checkpoints, which asks for a longer interval),
`504`/`503`/`502` for provider failures.

**`POST /api/risk/calculate/`** does only the risk part, from weather you already have, so it makes no
outside calls and is free to repeat. Request: `load_weight_lb` and `routes`, each with `route_id`,
`duration_seconds` and `checkpoints` (`checkpoint_id`, `distance_from_origin_miles` strictly
increasing from above 0, and `wind_mph`, `rain_inches_per_hour`, `snow_inches_per_hour`, which are all
numbers or all `null` when no forecast exists). Response: `load_weight_lb` and, per route, `summary`
and `checkpoints` shaped as above. It scores risk but does not recommend. How levels, miles and the
recommendation are worked out: [methodology](methodology.md).

Every error response uses one envelope:

```json
{ "error": { "code": "validation_error", "message": "The request data is invalid.", "details": {} } }
```

`details` appears only for validation errors.
