# Architecture and decisions

This document explains why the project is shaped the way it is. Each decision names the
alternative that was rejected, so a reviewer can disagree with a specific trade-off.

## 1. System shape

```
Browser (React SPA)  --JSON over HTTP-->  Django REST API  --HTTPS-->  Google Geocoding + Routes APIs   (default)
  :5173                    CORS                :8000         --HTTPS-->  OpenRouteService               (optional)
                                                             --HTTPS-->  Open-Meteo Forecast API
```

- The browser never talks to the routing provider or Open-Meteo. The backend does, so the routing key
  stays on the server and the analysis (risk scoring, recommendations) is testable Python.
- The only Google service the browser calls directly is the Maps JavaScript API, which draws the
  map and requires a browser-visible key (see "Secrets" below).
- The backend is stateless: no database, sessions or users. The only state is an in-process cache of
  weather forecasts, so a restart loses nothing that matters.

### Hosted topology (how it is meant to be deployed)

```
Vercel (static files from frontend/dist)  --https, CORS-->  Render web service (Gunicorn + Django)  -->  providers
```

The frontend is built with `VITE_API_BASE_URL` pointing at the Render address. The backend lists the exact
frontend origin in `CORS_ALLOWED_ORIGINS`. Neither side has been deployed from this repository yet; the
configuration (`render.yaml`, `frontend/vercel.json`) and the steps are in [DEPLOYMENT.md](DEPLOYMENT.md).

## 2. Backend

### Layering convention (applies to every domain app from Phase 2)

| Layer                | File                         | Responsibility                                                  | Must not                              |
| -------------------- | ---------------------------- | --------------------------------------------------------------- | ------------------------------------- |
| View                 | `views.py`                   | Translate HTTP to a service call and back                       | Contain business rules                |
| Serializer           | `serializers.py`             | Validate input, shape output                                    | Call external services                |
| Domain types         | `domain.py`                  | Frozen dataclasses shared by services; no framework imports     | Know about HTTP or Django             |
| Logic service        | `services/*_service.py`      | Business logic. Plain Python, unit-testable (e.g. `checkpoint_service`) | Do network I/O, know about requests |
| Integration service  | `services/*_service.py`      | One class per external API (e.g. `google_routes_service`). The only code that does network I/O, always through `core.upstream.UpstreamClient` | Contain business rules |
| Use-case service     | `services/*_planner_service.py` | Orchestrates the above (e.g. `route_planner_service`)        | Know about HTTP                       |
| Dependencies         | `dependencies.py`            | Builds services from Django settings                            | Contain logic                         |

Integration services take an optional `httpx.Client`, so tests run the real request-building and
parsing code against `httpx.MockTransport` with no network.

Phase 1 followed this on a small scale: `apps/core/views.py` calls `apps/core/services.get_health_report()`
and renders it with `HealthSerializer`. `routing` (Phase 2), `weather` (Phase 3), `risk` and
`recommendations` (Phase 4) all use the full layering. Dependencies run one way:
`recommendations` uses `routing`, `weather` and `risk`; `risk` uses none of them.

### Decisions

| Decision                                                           | Why                                                                                                                                                                                    | Rejected alternative                                              |
| ------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| **No database** (`DATABASES = {}`); no auth, sessions or admin apps | The service is a stateless proxy and analysis layer: no users, no stored data. Fewer moving parts, no migrations. Any accidental ORM use fails loudly instead of creating a SQLite file | Default SQLite: it works but silently adds state nobody asked for |
| **`apps/core`, a fifth app** not in the expected structure          | Health checks and the shared error handler belong to none of the four domains. Putting them in a domain app would couple that domain to unrelated code. This is the one deliberate deviation | Put the view in `config/` (mixes infrastructure into settings)    |
| **JSON-only DRF** (no browsable API)                                | It would need templates and static files this project does not otherwise use                                                                                                           | Default renderers                                                 |
| **Own ~50-line `config/env.py`** instead of django-environ          | Fewer dependencies. Every helper fails loudly on malformed values, so misconfiguration stops at startup                                                                               | `django-environ`                                                  |
| **`python-dotenv`** loads `backend/.env`                            | Standard way to give local development the same variables production gets from the real environment. Real variables win over the file                                                  | Requiring users to export variables by hand                       |
| **Required `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` defaults to false**  | Secure by default. A forgotten setting cannot silently run production in debug mode or with a published key                                                                            | A fallback "dev" key in settings                                  |
| **CORS locked to `/api/*`, listed origins, GET/POST/OPTIONS, and the `accept` and `content-type` headers** | Least privilege. The API has no auth or CSRF headers to allow                                                                                         | Allow-all (`CORS_ALLOW_ALL_ORIGINS`)                              |
| **One error envelope** (`apps/core/exceptions.py`)                  | The frontend can handle every failure with one parser. Services raise framework-free `ApplicationError` subclasses that carry their own status; one handler converts them. Unhandled errors return a generic message and log the full traceback, so internals never leak | Per-view `try/except`, or DRF's default mixed error shapes        |
| **Health check is liveness only**                                   | It must be cheap and must not spend Google quota or make an upstream outage look like an outage of this service                                                                        | Probing Google and Open-Meteo on every health call                |
| **Tests use `tests/settings.py`**                                   | `config.settings` reads the environment at import time, so a test-only settings module sets the environment first. The suite passes on a fresh clone with no `.env`                    | A `conftest.py` workaround. It runs too late, which was tried and failed |
| **`httpx`** for outbound calls, behind one `UpstreamClient` wrapper | Chosen by the project owner. The wrapper gives every provider the same timeout, the same mapping of failures to errors (timeout 504, throttled 503, other 502), and the same log hygiene | Calling `httpx` directly in each service |
| **Never log URLs, query strings or upstream exception text**        | Geocoding API v3 only accepts its key as a URL query parameter, and `httpx` error messages can embed the URL. Only exception *type* and HTTP status are logged; `httpx`/`httpcore` loggers are held at WARNING. Tests assert the key never reaches logs or responses | Relying on developers to remember |
| **Geocoding API v3**, not v4                                        | v3's response format is fully documented and stable. v4 accepts a header key (which would avoid the URL problem) but its response format was not verified. Revisit when it can be tested live | Geocoding v4 |
| **Server key only; browser key separate**                           | The Routes/Geocoding key never reaches the browser                                                                                                                                     | One shared key                                                    |
| **`TRAFFIC_AWARE` routing**                                         | Arrival times need traffic for the departure time. Costs more than traffic-unaware; documented in [api-setup.md](api-setup.md)                                                          | `TRAFFIC_UNAWARE` (cheaper, but no time-of-day effect)            |
| **Routing provider is a setting, Google by default** (`ROUTING_PROVIDER`) | Lets the app be tried end to end with a free OpenRouteService key. Both providers implement the same two small interfaces (`Geocoder`, `RoutesProvider`), so the planner, checkpoints, weather and risk code are identical. A typo in the setting stops startup, and a selected provider with no key answers `503 service_not_configured`: the app **never falls back to the other provider silently**, because that would change routes, traffic and cost without telling anyone | Always Google; or trying one provider and then the other on failure |
| **OpenRouteService limits are stated, not hidden**                  | It has no traffic and offers alternatives only under about 100 km, so a long trip returns one route. The planner adds a fixed notice whenever ORS is used (`provider_notices`), the existing "fewer than three routes" notice still applies, and the frontend needed no change. `departure_time` is accepted and ignored. Alternatives are requested only for short trips (that request takes 9 to 10 seconds live, so it alone gets a 30 second timeout) and a refusal (error 2004) is retried once without them | Faking alternatives, or sending a long-trip request that is certain to be refused |
| **ORS parsing is defensive about step `way_points`**                | ORS documents `way_points` as indexes into the route geometry but not whether the end index is inclusive. The parser reads them inclusively, drops the final zero-length "arrive" step, and drops *all* steps of a leg if any index is invalid or the drawn step lengths disagree with the stated distances by more than 5%. Arrival times then use the leg, and `eta_method` says `legs`. Nothing is guessed silently | Trusting the indexes blindly |
| **ORS key travels in the `Authorization` header only**              | The key never appears in a URL, so it cannot reach access logs. ORS error text can contain the user's coordinates, so only the HTTP status and ORS error code are logged | A key query parameter (which ORS also accepts) |
| **Steps, then legs, then route for arrival times**                  | Google gives steps only a static duration, so step durations are scaled to the traffic-aware leg duration. See [methodology.md](methodology.md)                                        | One average speed for the whole route                             |
| **Route-level errors are 422, not 404**                             | The URL is correct; the request cannot be fulfilled (address not found, no route). The error envelope carries a specific `code`                                                        | 404                                                               |
| **Addresses are not logged and not echoed in error messages**       | They are user-entered data. Errors name the field ("origin") instead                                                                                                                   | Logging queries for debugging                                     |
| **Django system checks run inside pytest**                          | A misconfiguration fails the test run instead of surfacing only when someone runs `manage.py check`                                                                                    | Relying on a separate manual step                                 |
| **Ruff for Python linting** (`backend/ruff.toml`, `python -m ruff check .`) | One fast tool for imports, unused code and common bug patterns, with a line length that matches the existing code. Its first run flagged a handful of style issues (import order, an over-long line, lambdas assigned to names), all fixed ([TESTING.md](TESTING.md)) | No linter                                                         |
| **Production security settings are opt-in environment variables**   | Local development stays on plain http, and a hosted deployment turns on exactly what its host needs (`DJANGO_TRUST_PROXY_SSL_HEADER`, `DJANGO_HSTS_SECONDS`, `DJANGO_SSL_REDIRECT`). A redirect setting without the proxy-header setting stops startup, because it would redirect forever. Tests start Django in a separate process with each combination | Hard-coding production values, or one `PRODUCTION=true` switch that hides what it changes |
| **On Render, trust the forwarded scheme for HSTS only; do not redirect from Django** | Render's documentation says its load balancer ends TLS and redirects http to https itself, but it does not say it sends `X-Forwarded-Proto`. Trusting the header is harmless if it is absent (no HSTS header is sent). Redirecting from Django would loop forever if it were absent. Check the HSTS header after the first deploy ([DEPLOYMENT.md](DEPLOYMENT.md)) | `DJANGO_SSL_REDIRECT=true` on Render                              |
| **Gunicorn with one worker and several threads** (`gunicorn.conf.py`) | The forecast cache is in process memory. More workers would each fetch their own copy and call Open-Meteo again for the same places. The work is waiting on other services, which threads handle well. A 90 second timeout covers a slow routing provider (OpenRouteService can take 10 to 15 seconds) | Several workers with separate caches, or the default 30 second timeout |
| **`/api/health/` is exempt from the https redirect and does no outside call** | The host's health probe may use plain http and must never spend quota or report another service's outage as this one's | Probing providers from the health check |
| **Weather is its own endpoint, not embedded in the routes response** | Routes cost Google quota and time; weather costs Open-Meteo quota and time. Keeping them apart lets weather be re-queried (new interval, later forecast hour) without re-planning routes, and each can fail on its own. Later phases compose them on the server | One combined endpoint that always calls both |
| **Weather is matched to each checkpoint's arrival time**            | A checkpoint 8 hours down the road is judged by the weather 8 hours from now. Matching is done on UTC epoch seconds, so zones and daylight saving cannot shift an hour                  | Using the forecast for the submission time                        |
| **Missing forecast data is explicit, never filled in**              | A checkpoint beyond the 16-day horizon, or with a missing value, is `unavailable` with a reason and null values. No current weather, neighbouring hour or last value is substituted. Tests cover each case | Clamping to the last hour, or treating missing as 0 (both would look like calm weather) |
| **Provider failure fails the whole weather request**                | A partial answer would let a route look safer than it was checked to be. Per-checkpoint gaps are different: they are reported as unavailable                                          | Returning whatever succeeded                                      |
| **Units requested explicitly and verified in the answer**           | The conversions assume km/h, mm and cm. If Open-Meteo's defaults ever changed, the call fails with 502 instead of producing wrong mph or inches                                        | Trusting the defaults                                             |
| **Rain is `rain + showers`; snow is `snowfall`**                    | Open-Meteo's `precipitation` includes snow's water equivalent and would count snow as rain too                                                                                          | Using `precipitation` as rain                                     |
| **Forecasts cached per ~1 km grid cell, with the window they cover** | A route has many nearby checkpoints and the same area is requested repeatedly (interval changes, retries). One lookup per cell saves quota. Storing the covered window prevents a short cached forecast from answering a longer trip | No cache, or a cache keyed only by coordinates                    |
| **Thresholds and load rules are data tables, not branching code**   | Each hazard's bands and each load rule are one visible list, so a reviewer can check them against the brief line by line, and a change is one edit. Boundary behaviour (inclusive or not) is a field, not a hidden `<` or `<=` | Nested `if` statements per level |
| **Risk is measured in miles by nearest checkpoint**                 | Counting checkpoints misstates exposure when spacing is uneven. Each stretch takes the weather of the nearest checkpoint along the route, so the stretches tile the route exactly once. Documented with an example in [methodology.md](methodology.md) | Counting checkpoints, or "the stretch before each checkpoint" |
| **Unknown weather is its own category**                             | It is never counted as Low (that would hide missing data) and never as a risk level (that would invent data). It is reported as `unknown_miles`, kept out of the average, and a route with no forecast cannot win | Treating missing as zero, or as the worst case |
| **Two endpoints: `/api/risk/calculate/` and `/api/routes/recommend/`** | Calculate is pure (no outside calls, so it is free to repeat and easy to test with exact inputs). Recommend runs the full pipeline for the dashboard. Both use the same `calculate_route_risk`, so they cannot disagree | A single endpoint, or recommendation inside the risk endpoint |
| **`recommendations/` depends on `risk/`, `routing/` and `weather/`, never the reverse** | The pipeline lives in the app that needs all three, so each lower app stays usable and testable on its own | Putting the pipeline in `routing` |
| **Load weight is required and never defaulted**                     | A default (such as an empty truck) would quietly change the safety result for a user who forgot the field | Defaulting to 0 |
| **Recommendation text only claims what is true**                    | Comparisons after the first measure name the route they are against ("quicker than Route 3"), and the message explains why any quicker route ranks lower. An earlier draft said "the quickest" about a route that was not | One-line "winner" text |
| **Django's cache framework (in-process by default) for the forecast cache** | No new dependency or service. A shared cache is configuration only. A cache error is treated as a miss so caching can never break the endpoint                              | Adding Redis now                                                  |
| **The forecast timeline is a stateless endpoint that re-reads only the weather** (`/api/routes/forecast-timeline/`) | The slider needs 49 departure shifts at once. The client sends back the routes it already has, so the server keeps no session and makes **no Google call**: routes and travel times are not re-queried (traffic at another hour is not modelled, and the response says so). One batched Open-Meteo call answers every shift | Re-running `/api/routes/recommend/` per hour (49 Google calls), or storing analyses on the server |
| **The timeline reuses the recommend pipeline** (`route_assessment.assess_route`)    | The recommend endpoint and every timeline step run the same function, so a shifted hour can never be judged by different rules than the planned one. A parity test compares step 0 with the real analysis | A second copy of the scoring for the timeline |
| **Timeline responses are built from plain dicts, not DRF serializers** (`weather_json`, `risk_json`) | Serializing 6,000 to 15,000 checkpoint-steps through DRF took 2.4 to 7.4 seconds. The hand-built builders are fast, and tests prove they produce exactly what the serializers do | Using the serializers (too slow), or dropping fields |
| **Gzip middleware and a 300 checkpoint cap**                        | The timeline holds every checkpoint at 49 hours: about 6 MB of JSON typically, 16 MB at the cap. Compression makes that 0.3 to 0.7 MB. Above the cap the request is refused with a clear message asking for a longer interval, rather than building something a browser cannot hold | No cap, or silently dropping checkpoints |
| **`risk_scales` come from the same tables as the risk rules** (`serialize_risk_scales`) | The heatmap legend shows the real thresholds. They cannot drift from the rules because they are generated from them, not retyped in the frontend | Hard-coding ranges in the legend |

### Logging

Console logging with timestamp, level and logger name, at the level set by `LOG_LEVEL` (a blank value means
the default, and a value that is not a log level stops startup with a clear message). Rules: never log request
URLs or headers that contain credentials. The Google Routes key goes in the `X-Goog-Api-Key` header and the
OpenRouteService key in the `Authorization` header (never the query string) so neither can end up in access
logs. Gunicorn's access log line has the method and path only, with no query string.

## 3. Frontend

### Layering

```
pages/  ->  features/* + components/*  ->  hooks/  ->  services/  ->  fetch
(wiring)      (render, wire events)    (state, effects)  (HTTP, validation)
```

A page wires features together. A component renders and wires events. A hook owns loading/error state
and cancellation. A service knows URLs and response shapes. Nothing flows upward: a service never
imports React. Rules that decide something (form validation in `trip-planning/tripFormModel.ts`, the
status line in `tripStatus.ts`, which route is selected in `useRouteSelection.ts`) are plain functions or
small hooks with their own tests, not logic inside components.

### Decisions

| Decision                                                              | Why                                                                                                                                                   | Rejected alternative                                          |
| --------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------- |
| **Native `fetch` in a small `apiClient`**, no axios or React Query     | One endpoint today. The client is ~100 lines, typed, cancellable and testable. Revisit if Phase 2 needs caching or retries                            | `axios`, `@tanstack/react-query`                              |
| **`apiRequest` returns `unknown`**; services validate the shape        | A type assertion on `response.json()` is a promise the compiler cannot check. A type guard at the boundary makes the TypeScript model honest         | `apiRequest<T>()` with a cast                                 |
| **All failures become `ApiError`** with a stable `code`                | Components and hooks branch on one type; network errors, HTTP errors and malformed bodies are handled uniformly                                       | Letting `TypeError` and `Response` escape                     |
| **No `Content-Type` header on bodyless requests**                      | It would turn every GET into a CORS preflight                                                                                                         | Always sending JSON headers                                   |
| **`strictPort: 5173`**                                                 | The backend CORS allow-list names this origin. Silently moving to 5174 would make every call fail with an opaque CORS error                           | Vite's default port fallback                                  |
| **Typed env access in `utils/env.ts`**                                 | One validated place reads `import.meta.env`. A bad URL fails at startup with the variable named                                                       | Reading `import.meta.env` throughout the code                 |
| **Type-aware ESLint** (`recommendedTypeChecked`) plus Prettier         | Catches real async bugs such as unawaited promises, which matters for an app built on API calls. `eslint-config-prettier` stops the two tools fighting | Syntactic-only linting                                        |
| **Vitest with fixed test env values**                                  | Shares Vite's pipeline, so no second transform config. Fixed `VITE_*` values keep tests independent of any developer's `.env`                         | Jest                                                          |
| **System font stack, no `@mui/icons-material`**                        | Avoids a font download and a large dependency for features not yet needed                                                                             | `@fontsource/roboto`, the full icon package                   |
| **`@vis.gl/react-google-maps`** for the map (chosen by the project owner) | Declarative `Map`, `Polyline` and `AdvancedMarker` components, and one `APIProvider` that loads the script once                                       | `@googlemaps/js-api-loader` with hand-written effects         |
| **Maps script loaded only when a browser key exists** (`GoogleMapsProvider`) | Without a key the page keeps working: the map area explains how to switch it on, and everything else (cards, checkpoint list, details) is unaffected. A context tells components what is available | Always mounting `APIProvider` and showing Google's error      |
| **Wire format parsed into camelCase domain types** (`services/parse.ts`, `tripAnalysisService.ts`) | Components never see an unchecked or snake_case value. A response of the wrong shape becomes an `invalid_response` error naming the field, not a crash while rendering | `response.json() as TripAnalysis`                             |
| **Checkpoint markers only for the selected route**                      | Three routes of 20 to 60 markers each would bury the map. The checkpoint list covers every route and works by keyboard                                | Markers for all routes                                        |
| **Route line colours differ from the risk colours**                     | A blue line must never be read as a risk level. Risk appears on markers, in words, and with a 1 to 5 score, so colour is never the only signal           | Colouring each route line by its risk                         |
| **Route lines decoded in the app** (`utils/polyline.ts`)                | The map's bounds can be worked out before Google's script has loaded, and no extra Google library is needed                                            | The Maps `geometry` library                                   |
| **Selection is derived, not stored** (`useRouteSelection`)              | A choice remembers the results it was made on and stops applying when they are replaced, so new results always start on the recommended route with no effect hook and no stale checkpoint | `useEffect` that resets state when the data changes           |
| **A newer analysis cancels an older one** (`useTripAnalysis`)           | Rapid interval changes always end on the last one chosen; a cancelled request can never overwrite newer results. The old results stay on screen, dimmed, while the new ones load | Disabling the form while loading                              |
| **Address suggestions are optional** (`usePlaceSuggestions`)            | They use Places API (New), which may not be enabled for the key. On any failure the field silently becomes plain text; the error text is never logged or shown, because it can carry request details | Failing the form when suggestions fail                        |
| **Informational alerts use `role="note"`; only real errors use `role="alert"`** | MUI's `Alert` announces itself as an urgent alert by default. A permanent "map is switched off" notice must not interrupt screen-reader users like a failure does | Leaving the default role                                      |
| **A route card is an `article` with a stretched title button, not one big button** | A card holds a list of figures, and a button may not contain structure. The route name is the only control (one tab stop); a pseudo-element stretches its click area over the whole card, so clicking anywhere selects the route. MUI's button had to be `position: static` for the overlay to span the card. An automated audit (axe-core) flagged accessibility violations in the earlier design and reports none now | One `role="button"` card, or a clickable `div`                |
| **The map code adds no listeners of its own**                          | Lines, circles and markers are the library's components (`Polyline`, `Circle`, `AdvancedMarker`), which attach their listeners on mount and remove them on unmount (checked in the installed version). The camera moves only when the planned trip changes | Hand-written `google.maps` objects and `addListener` calls    |
| **One slider moves the whole screen through one derived view** (`useForecastView`) | The trip at the chosen hour is an ordinary `TripAnalysis` (the planned one at 0 h, else the server's step applied to it), so every existing component works unchanged and nothing can show one hour while another shows a different hour | Passing the hour to every component |
| **The whole 0 to 48 h timeline is fetched once per analysis** (`useForecastTimeline`) | Moving the slider is instant and never waits on the network. A result applies only to the analysis it was loaded for, so new results never show an old timeline. The 0 h view is the analysis itself, so it works even if the timeline fails | One request per slider position |
| **The timeline is checked against the analysis it answers** (`checkTimelineMatches`) | A step is applied by position, so it must have exactly the same routes and checkpoints, and an entry for every whole hour. A mismatch becomes an `invalid_response` error instead of putting weather on the wrong checkpoint | Trusting the server |
| **`useDeferredValue` for drawing, not for data** | The slider thumb moves immediately; the heavier redraw may lag and skip hours while dragging. It never applies across different results, so new results are never shown as an old hour of them | Debouncing (the slider would feel stuck) |
| **Route lines, end pins and the camera ignore the forecast hour** (`TripMap`) | They are given only the planned trip and plain values, and are memoized. Moving the slider redraws only the risk markers and the heat circles whose colour changed, not the map. A test counts renders to prove it | Re-rendering the map from the shifted trip |
| **The heatmap is custom circles at the real checkpoints, not Google's `HeatmapLayer`** | `visualization.HeatmapLayer` is deprecated, and it smooths between points, which would invent weather nobody measured. Each circle is one real forecast value, drawn over the stretch the checkpoint stands for. Missing forecasts are faint grey circles | `HeatmapLayer`, or interpolating a grid |
| **Heat circles are not clickable and sit under the routes** | They are context. Clicks must reach the route lines and markers beneath them | Letting circles take clicks |
| **The legend gives counts as well as colours** (`HeatmapLegend`) | Colour alone fails for people who cannot tell the colours apart, and the map has no keyboard access. "Moderate: 25 to 34 mph (2 checkpoints)" says the same thing in words | A colour-only legend |

## 4. Secrets

| Secret                          | Lives in                  | Visible to browser? | Notes                                                              |
| ------------------------------- | ------------------------- | ------------------- | ------------------------------------------------------------------ |
| `DJANGO_SECRET_KEY`             | `backend/.env`; on Render, generated by the blueprint | No | Required; a different value per environment                |
| `GOOGLE_ROUTES_API_KEY`         | `backend/.env`; Render dashboard | **Never**    | Used only by the backend. Restrict it to the Routes and Geocoding APIs (and to server IPs where possible) |
| `OPENROUTESERVICE_API_KEY`      | `backend/.env`; Render dashboard | **Never**    | Optional provider; sent in the `Authorization` header only         |
| `VITE_GOOGLE_MAPS_API_KEY`      | `frontend/.env`; Vercel project settings | Yes, by design | Separate key, restricted to your site's HTTP referrers and the Maps JS API (and Places API (New) if you want address suggestions) |

`.gitignore` excludes every `.env*` file except `*.env.example`, and the whole `.claude/` folder (local tool
settings). Before the Phase 7 submission the files that git would commit were searched for the real key values
(loaded through Django settings, so no value was printed) and for key-shaped strings: none were found, apart from
obvious fake values that tests use to prove a key never leaks. The production bundle was also searched for
Google-key-shaped strings: none. Open-Meteo needs no key for its free tier.

## 5. Known gaps and limitations

Status words used here match [ASSESSMENT_READINESS.md](ASSESSMENT_READINESS.md): what was run live is said to
be live; what was only tested with stand-ins is said to be that.

- **Not deployed.** Nothing in this repository has been deployed to Render or Vercel, so no hosted address
  exists and no production acceptance test has been run. The configuration and instructions are ready
  ([DEPLOYMENT.md](DEPLOYMENT.md)). Render's own documentation says free instances are not for production use.

- **The OpenRouteService integration was run live once, on 2026-12-08, with a real free key**
  (`check_openrouteservice_integration`, two trips). Confirmed: the host (`api.heigit.org`; the old host
  answers 410), authenticated address lookup and directions, one route on a long trip and three on a short
  one, step-level arrival times, the 2004 limit error (HTTP 400) for alternatives on a long trip, the 2010
  point-not-found error (HTTP 404), an empty address result (`features: []`), a coarse match
  (`match_type` `fallback`), and 401 / 403 for a missing / invalid key. Not confirmed: error 2009, the 429
  rate limit, the daily-quota reply, timeouts, and that `way_points` end indexes are inclusive (the data is
  consistent with it). The full dashboard has not been driven through ORS in a browser. ORS and
  OpenStreetMap attribution and ORS's terms were not readable and the app shows no credit for them (see
  [api-setup.md](api-setup.md)).
- **The Google integrations (Geocoding, Routes) have not been run against live Google.** The code is
  tested against the documented formats using synthetic values and one real documented Routes
  example. The Routes field-mask paths for leg and step detail follow Google's schema but are not
  confirmed by an example in the docs. Run `python manage.py check_google_integration` with a real key to
  verify. If a mask path is rejected, the endpoint answers 502 and the log names the status.
- **Open-Meteo has been checked live** (`python manage.py check_weather_integration`): the response
  shape, units, hour selection and the beyond-horizon case were confirmed against real data, and
  `tests/fixtures/open_meteo_live_2_locations.json` is a real capture. Not exercised live: the
  rate-limit answer (the code follows the documentation) and timeouts.
- Weather uses the 10 m sustained wind speed, not gusts. See [methodology](methodology.md).
- **The full recommend pipeline has run live with OpenRouteService and Open-Meteo, not with Google.** On
  2026-12-08 the real `/api/routes/recommend/` endpoint returned real routes (three distinct routes for a
  short trip, one for a long trip), real forecasts at each arrival hour, risk levels, and a recommendation.
  It has not seen a real Google Routes answer; that needs a Google server key (run
  `python manage.py check_google_integration`).
- **The dashboard was driven in a real browser, but never with a Google browser key.** The production build
  was loaded in Microsoft Edge (through Playwright) against the real backend, and the page, the route cards, the
  checkpoint list, the slider, the heatmap controls, the error state and the mobile layout were exercised:
  the console had no errors, the page made one request for the analysis and one for the timeline and none
  while selecting or sliding, and an automated accessibility scan (axe-core) reported no violations on
  desktop or mobile. Because there was no browser key the **map itself was never drawn**: its routes,
  markers, heat circles and the address suggestions were tested only with the Maps library replaced by
  simple stand-ins, which check what the app asks the map to draw, not how Google draws it.
- **Address suggestions depend on Places API (New)**, which is not in the original list of APIs for the
  browser key. If it is not enabled, suggestions stay off and the form is unaffected.
- Map lines and markers cannot be reached by keyboard (Google's map does not offer it for lines). The
  route cards and checkpoint list do the same job and are fully keyboard and screen-reader accessible.
- The interval buttons re-run the analysis with the form's *current* values, not the values last sent.
  If the user edits an address and then changes the interval, the new address is analysed.
- The production bundle is about 650 kB (203 kB compressed), mostly Material UI, which triggers Vite's
  500 kB size warning. Splitting the map into a lazily loaded chunk is a small follow-up.
- Changing only the load weight in the dashboard will re-run `/api/routes/recommend/`, which repeats the
  Google calls. `/api/risk/calculate/` can re-score from weather already held, but does not recommend.
  If the extra Google cost matters, a recommendation option on that endpoint is a small addition.
- Weather gaps do not change the ranking; they are reported as caveats. See the decision in
  [methodology](methodology.md#a-decision-beyond-the-brief-missing-weather-and-ranking).
- The forecast cache is per server process. Several workers would each fetch their own copy.
- Alternative routes: Google controls how many are returned (documentation is inconsistent about whether
  the default route counts toward "up to three"), so the service accepts any number and caps at three.
- Unknown `/api/...` URLs return Django's default 404 page rather than the JSON envelope. The
  frontend client handles this (it reports `http_error`), but a JSON 404 handler is a small
  follow-up.
- `manage.py check --deploy` was run in two configurations on 2026-12-08:
  - With `DJANGO_DEBUG=false` and nothing else it reports `security.W003`, `W004` (no HSTS) and `W008` (no
    https redirect). W004 and W008 are the "turn on production settings" reminders.
  - With the production settings from `render.yaml` (`DJANGO_TRUST_PROXY_SSL_HEADER=true`,
    `DJANGO_HSTS_SECONDS=3600`, no Django redirect) it reports four notes, each a deliberate choice:
    - `security.W003` (CSRF middleware absent): intentional. The API uses no cookies or sessions, so
      there is no ambient credential for a cross-site request to abuse. Revisit if cookie auth is added.
    - `security.W005` (HSTS for subdomains) and `security.W021` (HSTS preload): both widen the commitment to
      every subdomain and to browsers' permanent lists. That is a decision for an owner of a custom domain, not
      for a service on a shared `onrender.com` address.
    - `security.W008` (no https redirect from Django): Render redirects http to https itself, and a Django
      redirect would loop forever if Render did not send the forwarded-scheme header (see the decision table).
      On a host that does send the header, set `DJANGO_SSL_REDIRECT=true` and W008 goes away.
    Two tests pin these exact sets (this one, and the same without W008 when the Django redirect is on), so a
    change cannot slip in unnoticed.
  - `W002` (no `X-Frame-Options`) was fixed by adding `XFrameOptionsMiddleware`.
- There is no CI pipeline. Run the checks listed in [TESTING.md](TESTING.md) before each release.
- Gunicorn could not be run in the development environment (it does not run on Windows) and Render's blueprint
  has not been applied, so the production start command and `render.yaml` are checked only for valid syntax and
  against Render's documentation, not by a deployment.
- The `core` app's error handler is tested in isolation; it is exercised end to end by the 405
  response test, and will be by Phase 2's validation and upstream-failure paths.
- **The forecast slider moves the departure but not the routes.** Travel times are those planned for the
  original departure; traffic at another hour is not re-queried from Google, so a route's duration (and
  with it the arrival times it implies) can be off if traffic differs. The screen and the API say so. A
  true per-hour re-plan would be one Google Routes call per hour, which is the cost the stateless
  timeline avoids.
- **The forecast timeline is capped at 300 checkpoints** across all routes (for example three routes of
  1,000 miles at 10 mile intervals). Above that the slider shows the server's message asking for a longer
  interval, and the planned results still work. Response size is about 6 MB raw, 0.3 MB gzipped, for a
  typical long trip.
- **The timeline and the heatmap have been checked live against Open-Meteo, not against Google.** The
  timeline endpoint made real Open-Meteo calls on 2026-12-08 (49 steps, a real beyond-horizon case, real
  gzip sizes), and a real capture is a test fixture (`frontend/src/test/fixtures/forecast_timeline_live.json`;
  its coordinates are hand-picked road points, not a Google route). The route a user sees still needs
  a Google key, so the slider and heat circles have never been drawn over a real Google map.
- **Heat circles overlap where routes run close together** (near the start and end). They are translucent so
  both stay visible; the checkpoint lists and the legend counts carry the exact values.
- The legend colours the heatmap by each hazard's level **after** load rules, so a heavy load can make a
  wind circle one level worse than the speed alone; the legend ranges are the weather bands before load
  rules, and a note says how many checkpoints the load raised.
