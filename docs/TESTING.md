# Testing

What is tested, how to run it, what was checked against live services, and what was not. Results are from
**2026-12-08** on the final code; nothing here was estimated. Where a check could not be run, that is stated.

## Summary

| Check                                  | Command (from the folder shown)                  | Result on 2026-12-08                           |
| -------------------------------------- | ------------------------------------------------ | ---------------------------------------------- |
| Backend tests                          | `backend/`: `python -m pytest`                   | **946 passed** (about 6 seconds)               |
| Python lint                            | `backend/`: `python -m ruff check .`             | All checks passed                              |
| Django system checks                   | `backend/`: `python manage.py check`             | No issues                                      |
| Django production checks               | `backend/`: `manage.py check --deploy`           | Only the documented notes (see [Deployment checks](#deployment-checks)) |
| Frontend tests                         | `frontend/`: `npm test`                          | **413 passed** in 33 files (about 36 seconds)  |
| ESLint (type-aware)                    | `frontend/`: `npm run lint`                      | No problems                                    |
| Prettier                               | `frontend/`: `npm run format:check`              | All files formatted                            |
| TypeScript (strict)                    | `frontend/`: `npm run typecheck`                 | No errors                                      |
| Production build                       | `frontend/`: `npm run build`                     | Built; about 650 kB (203 kB gzipped), Vite's size warning only |

The backend suite needs no `.env` file and makes **no network calls**. The frontend suite makes none either. Code
coverage was **not measured**, so no coverage percentage is claimed.

## How the tests avoid the network

- **Outbound HTTP** goes through one wrapper (`UpstreamClient`) over `httpx`, and every integration service accepts an
  `httpx.Client`. Tests pass a client with `httpx.MockTransport`, so the real request-building and response-parsing
  code runs against fixed responses.
- **Fixtures are real where possible.** `backend/tests/fixtures/open_meteo_live_2_locations.json` and
  `frontend/src/test/fixtures/forecast_timeline_live.json` are captures of real Open-Meteo answers. The OpenRouteService
  error bodies for a missing or invalid key are real, captured responses. The Google Routes example is the one in
  Google's documentation. The Google test data is otherwise synthetic, built to Google's documented formats.
- **Settings:** `tests/settings.py` forces the Google provider and clears the OpenRouteService key, so the result
  never depends on a developer's `backend/.env`.
- **The map** (`@vis.gl/react-google-maps`) is replaced by simple stand-ins in the frontend tests. They check what the
  app *asks the map to draw* (which routes, markers and circles, with which colours), not how Google draws it.

## Backend: what each area verifies

| Area (tests)                | Files                                                                                         | What it checks |
| --------------------------- | --------------------------------------------------------------------------------------------- | -------------- |
| **Routing (261)**           | `test_google_routes_service`, `test_geocoding_service`, `test_openrouteservice_service`, `test_openrouteservice_api`, `test_provider_selection`, `test_route_alternatives_api`, `test_route_planner_service`, `test_checkpoint_service`, `test_geometry`, `test_serializers` | Google Routes and Geocoding requests and parsing; OpenRouteService requests, parsing, limits and error codes; choosing the provider and never falling back silently; up to three alternatives; checkpoint placement at 10, 25 and 50 miles; distances along the route; arrival times from steps, then legs, then the route; input validation |
| **Weather (136)**           | `test_open_meteo_service`, `test_units`, `test_forecast_selection`, `test_weather_checkpoint_service`, `test_weather_cache_service`, `test_weather_api` | The Open-Meteo request and batching; conversion to mph and inches per hour and checking the units in the answer; choosing the forecast hour closest to arrival (including timezone and horizon edges); missing data reported as unavailable, never filled in; the cache; the endpoint |
| **Risk (323)**              | `test_weather_risk_service`, `test_load_risk_service`, `test_route_risk_aggregation_service`, `test_risk_api`, `test_assessment_boundaries` | Level for each hazard; load rules; the highest level wins; risk miles by nearest checkpoint; the distance-weighted average; unknown miles; the endpoint and its validation; **every boundary value** (below) |
| **Recommendations (133)**   | `test_route_recommendation_service`, `test_trip_analysis_service`, `test_recommend_api`, `test_forecast_timeline_service`, `test_forecast_timeline_api`, `test_forecast_timeline_serialization` | Ranking order and tie-breaks; No Travel routes excluded; no safe route; weather unavailable; the wording of the reason; the whole pipeline; the 0 to 48 hour timeline, including a test that step 0 equals the real analysis |
| **Core (93)**               | `test_env`, `test_upstream`, `test_exceptions`, `test_cors`, `test_health`, `test_geo`, `test_django_checks`, `test_production_settings` | Environment parsing that fails loudly; timeouts mapped to 504, rate limits to 503, other failures to 502; the error envelope; CORS; the health check; Django checks; production settings (each combination is started in a separate process) |

The five areas total 946 tests.

### Boundary values (`tests/risk/test_assessment_boundaries.py`, 89 tests)

Every value is posted to the real `/api/risk/calculate/` endpoint and the level in the response is checked.

| Hazard | Values tested                                           | Where the level changes                                   |
| ------ | ------------------------------------------------------- | --------------------------------------------------------- |
| Wind (mph)    | 24, 25, 34, 35, 44, 45, 54, 55                   | Low to 24, Moderate 25, 34 / High 35, 44 / Severe 45, 54 / No Travel 55 |
| Rain (in/h)   | 0.09, 0.10, 0.24, 0.25, 0.49, 0.50, 1.00, 1.01   | Low 0.09 / Moderate 0.10, 0.24 / High 0.25, 0.49 / Severe 0.50, 1.00 / No Travel 1.01 |
| Snow (in/h)   | 0.49, 0.50, 0.99, 1.00, 1.99, 2.00, 3.00, 3.01   | Low 0.49 / Moderate 0.50, 0.99 / High 1.00, 1.99 / Severe 2.00, 3.00 / No Travel 3.01 |
| Load (lb)     | 30,000, 30,001, 40,000, 40,001, with wind in each load band | "Over" is strict: exactly 30,000 and 40,000 do **not** trigger the rule; 30,001 and 40,001 do |

Rain of exactly 1.00 in/h and snow of exactly 3.00 in/h are Severe; only more is No Travel. At 55 mph and above
the result is No Travel for any load, and (by design) the response reports a load rule only when the rule actually
raised the level, so at 55 mph it is the weather level that decides.

The boundary tests were also checked by breaking the thresholds on purpose (for example turning a "greater than"
into "greater than or equal to") and confirming a test failed each time.

### Validation and errors

Invalid input is rejected with `400` and the error envelope (missing or negative load, load over 200,000, a
non-finite number, an unknown interval, a departure in the past or beyond 16 days, duplicate or non-increasing
checkpoints, too many checkpoints, a wrong shape). Address not found and no drivable route are `422`. Provider
timeouts, rate limits and failures are `504`, `503` and `502`. A missing server key is `503
service_not_configured`. Tests also assert that no API key appears in any response or log line.

## Frontend: what each file verifies

413 tests in 33 files (Vitest and Testing Library, in a simulated browser):

| Concern                  | Files |
| ------------------------ | ----- |
| **Trip form**            | `TripPlanningForm.test.tsx`, `tripFormModel.test.ts`, `AddressField.test.tsx`, `tripStatus.test.ts` |
| **Route cards and comparison** | `RouteCard.test.tsx`, `RouteComparison.test.tsx`, `RecommendationBanner.test.tsx` |
| **Selection**            | `useRouteSelection.test.ts`, `CheckpointList.test.tsx`, `CheckpointDetailsPanel.test.tsx` |
| **Map**                  | `TripMap.test.tsx` (routes, markers, selection, camera, no redraw when the slider moves), `GoogleMapsProvider.test.tsx` |
| **Forecast slider**      | `ForecastSlider.test.tsx`, `forecastView.test.ts`, `useForecastView.test.ts`, `useForecastTimeline.test.ts`, `forecastTimelineService.test.ts` |
| **Heatmap**              | `HeatmapControls.test.tsx`, `HeatmapLegend.test.tsx`, `heatLayers.test.ts` |
| **Risk display**         | `riskLevels.test.ts`, `RiskLegend.test.tsx` |
| **Loading, error and empty states; the whole page** | `DashboardPage.test.tsx` (the largest file: loading overlay, error alerts, no safe route, weather unavailable, notices, selection across the page, slider and heatmap together), `useTripAnalysis.test.ts` (a newer analysis cancels an older one), `App.test.tsx` |
| **API layer and helpers** | `apiClient.test.ts`, `tripAnalysisService.test.ts`, `healthService.test.ts`, `useHealthCheck.test.ts`, `HealthStatusCard.test.tsx`, `env.test.ts`, `format.test.ts`, `polyline.test.ts` |

**Responsive layout is not covered by these tests**: a simulated browser has no real layout. It was checked in a real
browser instead (next section).

## Checked against live services (2026-12-08)

These ran for real, outside the test suite. They are the evidence behind the statements in the other documents.

| Check | Result |
| ----- | ------ |
| **Open-Meteo** (`check_weather_integration`, and every analysis below) | Response shape, units, hour selection and the beyond-horizon case confirmed against real data. A real capture is a test fixture. |
| **OpenRouteService** (`check_openrouteservice_integration`, real free key) | Address lookup and directions worked. Confirmed: host, authentication, three routes on a short trip, one on a long trip, step-level arrival times, the "alternatives too long" limit error, point-not-found, empty address result, coarse match, and 401 / 403 for a missing / invalid key. A request for alternatives takes 9 to 10 seconds, so it has a 30 second timeout. **Not** confirmed: error 2009, 429 rate limit, daily quota reply, timeouts. |
| **Whole analysis, no stand-ins** (the real `/api/routes/recommend/` with live OpenRouteService and live Open-Meteo) | Chicago to Joliet, 35,000 lb, 25 mile interval: 3 routes with 3 different shapes (43.4, 48.9 and 48.9 miles), forecast found for every checkpoint, all Low, route 1 recommended because it matches the others on risk and is quicker. Dallas to Houston, 45,000 lb, 50 mile interval: 1 route (235.5 miles, 5 checkpoints, all with forecasts) with the "only one route available" notice. |
| **No repeated weather requests** (outgoing calls counted) | First analysis: 1 Open-Meteo call. The same trip again: 0. The same trip with a different load: 0. One forecast timeline (all 49 hours): 1 call. The same timeline again, or with a different load: 0. |

The routing calls (2 address lookups and 1 directions request) are made again for each analysis, by design: only
weather is cached, because routes depend on traffic and the departure time.

### Real-browser audit of the production build

The production build (`npm run build`, served by `vite preview`) was loaded in Microsoft Edge, driven by Playwright,
against the real backend (live OpenRouteService and Open-Meteo), in a desktop-sized and a mobile-sized window. The
audit scripts are **not** part of the repository (Playwright is not a project dependency); this section records
what they found.

| Check | Result |
| ----- | ------ |
| Browser console | No errors or warnings |
| Requests | 1 health request on load; 1 analysis request and 1 timeline request per analysis; **0** requests from selecting routes or checkpoints, moving the slider, or changing the heatmap layer |
| Accessibility scan (axe-core) | 0 violations on desktop and on mobile. (This scan covers the page, not Google's map, which was not shown: there was no browser key.) |
| Route cards | Clicking anywhere on a card, or pressing Enter or Space on its title, selects the route; exactly one tab stop per card; selection makes no new request |
| Mobile | No horizontal overflow |
| Error state | With the backend made to answer 503, the page shows its error state |
| Slider and heatmap controls | Work, with no console errors and no extra requests |

Earlier scans found accessibility problems that were fixed (the route card structure, spinners being announced, a
toggle button's colour contrast, labels on checkpoint list entries); the scan now reports none.

## Code quality checks

- `python -m ruff check .` is clean. Its first run flagged a handful of style issues (import order, an over-long line,
  `dict.fromkeys`, lambdas assigned to names), which were fixed.
- No `console.log`, `debugger`, `print` debugging, TODO or FIXME markers, skipped tests or focused tests remain in
  the source.
- The files git would commit were searched for the real key values (loaded through Django settings so they were never
  printed) and for key-shaped strings: no match, except fake placeholder values that tests use to prove a key never
  leaks. The production bundle contains no Google-key-shaped string.
- The map code adds no event listeners of its own; the library's components attach and remove theirs, and the
  installed version was checked to do so. The camera moves only when the planned trip changes, and the route lines
  and end pins are memoized, so moving the slider does not redraw them (a test counts renders).

### Deployment checks

`python manage.py check --deploy` with the production settings from `render.yaml` reports exactly four notes, and
two tests pin the sets so they cannot drift: `W003` (no CSRF middleware: the API has no cookies or sessions),
`W005` and `W021` (HSTS for subdomains and preload: decisions for an owner of a custom domain), and `W008` (no https
redirect from Django, because Render redirects itself and a Django redirect could loop). Details are in
[ARCHITECTURE.md](ARCHITECTURE.md#5-known-gaps-and-limitations) and [DEPLOYMENT.md](DEPLOYMENT.md).

## Not tested

| Not tested | Why |
| ---------- | --- |
| **Live Google Routes and Geocoding** | No Google server key was available. The code follows Google's documentation and one documented real example. Run `python manage.py check_google_integration` with a key to verify. |
| **The Google map drawing the routes, markers, heat circles and address suggestions** | No Google browser key was available. Tested only with stand-ins for the map library. |
| **Gunicorn and the Render blueprint** | Gunicorn does not run on Windows, and the blueprint has not been applied. `render.yaml` parses as YAML and was checked against Render's documentation. |
| **Any hosted deployment** | Not deployed. |
| **Code coverage** | Not measured. |
| **Real timeouts and rate limits from the providers** | The code paths are tested with simulated failures. The real answers were not triggered. |

## Manual acceptance checklist (for someone with the keys)

1. Backend: `python manage.py check_google_integration` succeeds with your server key.
2. Start both servers with the browser key set in `frontend/.env`. The "Backend status" card says Online.
3. Plan a real trip (try one of 100 to 500 miles). Confirm: up to three routes with different shapes, the weather at
   each checkpoint matches the arrival hour, the risk levels follow the tables in the README, the recommendation
   makes sense, and the map shows every route.
4. Click a route line, a marker and a card. Move the slider and switch heatmap layers on the real map.
5. Repeat the same trip: the second run should be quick for weather (cached) and the browser console should be empty.
6. Open the page at a narrow width and confirm nothing overflows.
7. Look in the browser's network panel and confirm no API key for the server APIs appears in any request, and the
   Maps key appears only in the request to Google's maps script.
