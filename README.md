# Weather-Aware Truck Routing

A full-stack application that plans truck routes and judges the weather along them. A dispatcher enters a
trip, a load weight and a departure time. The app finds up to three driving routes, places checkpoints along
each one, looks up the forecast for the moment the truck will reach each checkpoint, scores the risk from wind,
rain and snow (with extra rules for heavy loads), and recommends a route. Everything is shown on an interactive
map with a weather heatmap and a slider that moves the departure up to 48 hours later.

**Status:** built and tested locally; **not yet deployed**. See [Project status](#project-status) for exactly what
was verified and what was not.

Documentation: [Architecture](docs/ARCHITECTURE.md) · [API reference](docs/API.md) · [API keys setup](docs/api-setup.md) ·
[Methodology](docs/methodology.md) · [Testing](docs/TESTING.md) · [Deployment](docs/DEPLOYMENT.md) ·
[Assessment readiness](docs/ASSESSMENT_READINESS.md) · [Loom script](docs/LOOM_SCRIPT.md)

## Contents

- [Features](#features) · [Architecture](#architecture) · [Tech stack](#tech-stack) · [Folder structure](#folder-structure)
- [Prerequisites](#prerequisites) · [Local setup](#local-setup) · [Environment variables](#environment-variables)
- [API configuration](#api-configuration) · [Using the dashboard](#using-the-dashboard) · [Running the tests](#running-the-tests)
- [Deployment](#deployment) · [Risk methodology](#risk-methodology) · [Recommendation methodology](#recommendation-methodology)
- [Known limitations](#known-limitations) · [Project status](#project-status)

## Features

- **Up to three routes** between two free-text addresses, each with distance, travel time and arrival time.
- **Checkpoints every 10, 25 or 50 miles** along each route, each with its own estimated arrival time.
- **Weather at arrival, not now:** wind, rain and snow from Open-Meteo for the forecast hour closest to when the
  truck reaches each checkpoint. Units are converted to mph and inches per hour.
- **Five risk levels** (Low, Moderate, High, Severe, No Travel) per hazard and per checkpoint, with load-weight rules
  for wind. Every result says why, in words.
- **Risk in miles, not checkpoint counts,** with a distance-weighted average risk per route.
- **A recommendation** with a reason, including why a faster route ranked lower. It never calls a route "safe", and
  says **No safe route** when every route contains a No Travel stretch.
- **Interactive map:** every route in its own colour, the selected route highlighted, risk markers at checkpoints.
- **Weather heatmap** (wind, rain or snow): one circle per real checkpoint, no smoothing between points.
- **Forecast slider (0 to 48 hours):** moves the departure later and re-assesses the whole trip together.
- **Honest about gaps:** a missing forecast is shown as "No forecast", never as Low.
- **Two routing providers:** Google (default) or OpenRouteService (optional, free, for trying the app without a Google key).

## Architecture

```
Browser (React SPA)  --JSON over HTTP-->  Django REST API  --HTTPS-->  Google Geocoding + Routes   (default)
                                          (stateless, no DB) --HTTPS-->  OpenRouteService           (optional)
                                                             --HTTPS-->  Open-Meteo Forecast API
```

The browser only calls the backend (and the Google Maps script, to draw the map). The backend does the routing and
weather requests, so the routing key stays on the server, and the analysis is plain, tested Python. Each backend app
is layered (views, serializers, services, one network client). The frontend is layered the same way (pages, features,
hooks, services). The reasoning behind each decision, with the alternative that was rejected, is in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tech stack

| Layer    | Stack                                                                                           |
| -------- | ----------------------------------------------------------------------------------------------- |
| Frontend | React 19, TypeScript, Vite, Material UI, Google Maps JavaScript API via `@vis.gl/react-google-maps` |
| Backend  | Python 3.12+, Django 6.1, Django REST Framework, `httpx`, Gunicorn (production), pytest, Ruff   |
| External | Google Geocoding and Routes APIs (default), OpenRouteService (optional), Open-Meteo Forecast API (no key) |
| Hosting  | Backend on Render, frontend on Vercel (configuration included, not yet deployed)                |

## Folder structure

```
.
├── frontend/                 React + TypeScript + Vite single-page app
│   ├── vercel.json           Vercel build and security-header settings
│   └── src/
│       ├── pages/            DashboardPage: wires the features together, holds no business logic
│       ├── components/
│       │   ├── layout/       Header (trip status), footer (data credits), responsive page frame
│       │   ├── maps/         Google Maps provider, TripMap, heat layer, markers, "map unavailable" message
│       │   └── common/       ErrorAlert, LoadingOverlay
│       ├── features/
│       │   ├── trip-planning/   Form, validation model, address suggestions, analysis hook, status
│       │   ├── routing/         Route cards, comparison, checkpoint list, route colours, selection hook
│       │   ├── weather/         Forecast readout, Open-Meteo credit
│       │   ├── risk/            Risk colours, chips, miles bar, legend, checkpoint details
│       │   ├── forecast/        0 to 48 hour slider, timeline loading, the trip at the chosen hour
│       │   ├── heatmap/         Layer selector (wind, rain, snow), heat points, legend
│       │   ├── recommendations/ The recommended-route section
│       │   └── health/          Backend status card
│       ├── hooks/            Reusable React hooks (state + side effects, no markup)
│       ├── services/         API client, response parsers, per-resource API functions (no React)
│       ├── types/            TypeScript models shared across the app
│       ├── utils/            Pure helpers (environment, formatting, polyline decoding)
│       └── theme/            Material UI theme
├── backend/                  Django + DRF API
│   ├── config/               Settings, root URLs, WSGI, environment helpers
│   ├── gunicorn.conf.py      Production server settings
│   ├── ruff.toml             Python lint rules
│   ├── apps/
│   │   ├── core/             Shared plumbing: health check, error handling, upstream HTTP client
│   │   ├── routing/          Geocoding, Google Routes, optional OpenRouteService, checkpoints
│   │   ├── weather/          Open-Meteo forecasts at arrival time, caching
│   │   ├── risk/             Risk levels, load rules, risk miles
│   │   └── recommendations/  Route ranking, the full analysis and the 0 to 48 hour forecast timeline
│   └── tests/                pytest suite (946 tests)
├── docs/                     Architecture, API, testing, deployment, methodology, readiness, Loom script
├── render.yaml               Render blueprint for the backend
└── README.md
```

## Prerequisites

- **Node.js** 22.13 or newer (developed on 24) and npm
- **Python** 3.12 or newer (developed on 3.13)

No Docker and no database are needed. The API is stateless.

## Local setup

You need two terminals: one for the backend, one for the frontend.

### 1. Backend

```powershell
cd backend

# Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows PowerShell
# source .venv/bin/activate         # macOS / Linux

# Install dependencies (runtime + test and lint tooling)
pip install -r requirements-dev.txt

# Create your local environment file, then set DJANGO_SECRET_KEY in it
copy .env.example .env              # macOS / Linux: cp .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
# paste the printed value after DJANGO_SECRET_KEY= in backend/.env, and add a routing key (see API configuration)

# Start the API on http://localhost:8000
python manage.py runserver
```

Check it: <http://localhost:8000/api/health/> should return
`{"status":"ok","service":"weather-aware-truck-routing-api"}`.

### 2. Frontend

```powershell
cd frontend
npm install
copy .env.example .env              # macOS / Linux: cp .env.example .env
npm run dev                         # http://localhost:5173
```

Open <http://localhost:5173>. The "Backend status" card shows **Online** when the frontend can reach the API.
The dev server uses port 5173 strictly (it fails instead of picking another port) because the backend's CORS
allow-list names that exact origin.

## Environment variables

Real environment variables always override values in `.env`. Never commit `.env` files (they are git-ignored; only
the `.env.example` templates are committed).

### Backend (`backend/.env`)

| Variable               | Required | Default                                       | Purpose                                             |
| ---------------------- | -------- | --------------------------------------------- | --------------------------------------------------- |
| `DJANGO_SECRET_KEY`    | yes      | none (startup fails with a clear message)     | Django cryptographic signing key                    |
| `DJANGO_DEBUG`         | no       | `false`                                       | Debug mode. `true` for local development only       |
| `DJANGO_ALLOWED_HOSTS` | no       | `localhost,127.0.0.1`                         | Comma-separated host names the API will serve       |
| `CORS_ALLOWED_ORIGINS` | no       | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated browser origins allowed to call `/api/*`. Exact origins, no trailing slash |
| `LOG_LEVEL`            | no       | `INFO`                                        | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. Blank means the default; anything else stops startup |
| `ROUTING_PROVIDER`     | no       | `google`                                      | `google` or `openrouteservice`. Any other value stops startup |
| `GOOGLE_ROUTES_API_KEY`| with Google | empty                                      | Google **server** key (Routes + Geocoding APIs). **Server-side only** |
| `GOOGLE_GEOCODING_API_KEY` | no   | `GOOGLE_ROUTES_API_KEY`                       | Optional separate key for geocoding                 |
| `OPENROUTESERVICE_API_KEY` | with OpenRouteService | empty                    | Free OpenRouteService key. **Server-side only**     |
| `UPSTREAM_TIMEOUT_SECONDS` | no   | `10`                                          | Timeout for every outbound third-party API call     |
| `WEATHER_CACHE_TTL_SECONDS` | no  | `1800`                                        | How long a fetched forecast is reused (per ~1 km grid cell) |
| `DJANGO_TRUST_PROXY_SSL_HEADER` | production | `false`                              | Trust `X-Forwarded-Proto` from the host's TLS proxy (only behind one) |
| `DJANGO_HSTS_SECONDS`  | production | `0`                                         | `Strict-Transport-Security` lifetime. Start small (3600) and raise it once https works |
| `DJANGO_SSL_REDIRECT`  | no       | `false`                                       | Redirect http to https from Django. Needs the proxy setting. Off on Render (Render redirects) |
| `RENDER_EXTERNAL_HOSTNAME` | set by Render | none                                  | Allowed automatically as a host                     |

### Frontend (`frontend/.env`)

| Variable                   | Required | Default                 | Purpose                                      |
| -------------------------- | -------- | ----------------------- | -------------------------------------------- |
| `VITE_API_BASE_URL`        | hosted builds | `http://localhost:8000` | Base URL of the Django API. A Vercel build refuses to run without an `https://` value |
| `VITE_GOOGLE_MAPS_API_KEY` | for the map | empty                | Browser key for the Google Maps JavaScript API. Without it the page still works; the map shows setup help and address suggestions are off |
| `VITE_GOOGLE_MAPS_MAP_ID`  | no       | `DEMO_MAP_ID`           | Google map ID, needed for the risk markers. The default is Google's demo ID; create your own for custom styling |

Everything in `frontend/.env` is **public**: Vite bundles every `VITE_*` variable into the build. Never put a secret there.

## API configuration

Full steps and costs: [docs/api-setup.md](docs/api-setup.md). In short:

- **Google (default).** Create a **server** key with the Routes API and Geocoding API enabled and put it in
  `backend/.env` as `GOOGLE_ROUTES_API_KEY`. Create a **separate browser** key with the Maps JavaScript API (and
  Places API (New), if you want address suggestions), restricted to your site's HTTP referrers, and put it in
  `frontend/.env` as `VITE_GOOGLE_MAPS_API_KEY`. The two keys are different on purpose: the server key never reaches
  the browser. Check the server key with `python manage.py check_google_integration`.
- **OpenRouteService (optional, free).** Set `ROUTING_PROVIDER=openrouteservice` and `OPENROUTESERVICE_API_KEY`.
  Routes and addresses then come from OpenRouteService. It has **no live traffic**, and gives alternative routes
  only for trips under about 100 km, so a long trip returns one route. Both limits are shown to the user as notices.
  The map in the browser still needs the Google browser key. Check with `python manage.py check_openrouteservice_integration`.
- **Open-Meteo (weather).** No key. Check with `python manage.py check_weather_integration`. Free,
  non-commercial tier, CC BY 4.0 credit (shown in the app).

## Using the dashboard

Run both servers (see [Local setup](#local-setup)) and open <http://localhost:5173>.

1. Fill in the **sidebar form**: origin, destination, departure date and time, load weight (pounds, required and
   never defaulted) and the checkpoint interval (10, 25 or 50 miles). With a browser key that also allows the Places
   API (New), address suggestions appear as you type. Choose **Generate routes**.
2. The page shows the **recommended route** with the reason, an **interactive map**, **route comparison cards**
   (distance, time, miles at each risk level, average risk, status) and the **checkpoint details** (arrival time,
   wind, rain, snow, the risk of each hazard, overall risk and why).
3. Choose a route (card, map line or the banner button) and a checkpoint (list or map marker). Changing the
   **interval** re-runs the analysis straight away, using whatever the form currently holds.
4. Move the **forecast slider** (0 to 48 hours). It moves the *departure* later by that many hours and re-assesses
   the whole trip as if the truck left then. **Back to planned departure** returns to exactly the results you asked for.
5. Pick a **heatmap layer** (Off, Wind, Rain or Snow). Each circle is one real checkpoint, coloured by risk level.
   The legend gives each level's weather range and how many checkpoints are at that level, so colour is never the
   only signal.

**What the slider does not do.** It re-reads the *weather* for a later departure. It does not ask the routing provider
for new routes or travel times, so traffic at another hour is not modelled. The slider says so on screen. A forecast
that does not exist at the chosen hour (the provider looks about 16 days ahead) is shown as **No forecast** (grey).

Risk colours: Low green, Moderate yellow, High orange, Severe red, No Travel dark red. Risk is always shown as words
and a score as well as colour.

## Running the tests

### Backend (from `backend/`, virtual environment active)

```powershell
python -m pytest                    # 946 tests; needs no .env file and makes no network calls
python -m ruff check .              # Python lint
python manage.py check              # Django system checks
python manage.py check --deploy     # production checks (see docs/DEPLOYMENT.md for the expected notes)
python manage.py check_weather_integration           # live smoke test of Open-Meteo (internet only, no key)
python manage.py check_openrouteservice_integration  # live smoke test of OpenRouteService (needs its free key)
python manage.py check_google_integration            # live smoke test of the Google APIs (needs your server key)
```

### Frontend (from `frontend/`)

```powershell
npm test                            # 413 unit and component tests (Vitest, Testing Library)
npm run lint                        # ESLint, including type-aware rules
npm run format:check                # Prettier verification (use `npm run format` to fix)
npm run typecheck                   # TypeScript strict type check
npm run build                       # type check + production build into dist/
```

What the tests cover, what was checked live, and what was not: [docs/TESTING.md](docs/TESTING.md).

## Deployment

The backend is meant for **Render** (a web service running Gunicorn) and the frontend for **Vercel** (static files).
The configuration is included: [render.yaml](render.yaml) and [frontend/vercel.json](frontend/vercel.json). The
complete steps, every environment variable, the Google key restrictions and a post-deploy checklist are in
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). In outline:

1. Push the repository to GitHub.
2. **Render:** create a Blueprint from the repository (it reads `render.yaml`), then in the dashboard enter
   `ROUTING_PROVIDER`, the matching routing key, and `CORS_ALLOWED_ORIGINS` (set after step 3).
3. **Vercel:** import the repository with root directory `frontend`, and set `VITE_API_BASE_URL` (the Render address,
   `https://...`) and `VITE_GOOGLE_MAPS_API_KEY` (the browser key). Deploy.
4. Put the Vercel address into Render's `CORS_ALLOWED_ORIGINS` (exact origin, no trailing slash), and into the Google
   browser key's allowed referrers. Redeploy the frontend after any change to a `VITE_*` value.

> **Not deployed yet.** No hosted address exists, and the deployment configuration has been checked for valid syntax
> and against the platform documentation but not applied. Render's documentation says free instances are not meant
> for production use, and they sleep after 15 minutes without traffic (the first request after that takes about a minute).

## Risk methodology

Full rules, examples and the reasoning for each choice: [docs/methodology.md](docs/methodology.md). In short:

Wind, rain and snow are classified separately, using the real value (so "25 to 34 mph" means 25 up to but not including 35):

| Level | Wind (mph) | Rain (in/h) | Snow (in/h) |
| --- | --- | --- | --- |
| Low | under 25 | under 0.10 | under 0.5 |
| Moderate | 25 to under 35 | 0.10 to under 0.25 | 0.5 to under 1.0 |
| High | 35 to under 45 | 0.25 to under 0.50 | 1.0 to under 2.0 |
| Severe | 45 to under 55 | 0.50 to 1.00 | 2.0 to 3.0 |
| No Travel | 55 or more | over 1.00 | over 3.0 |

**Load rules** apply to wind only, and can raise a level, never lower it ("over" is strict, so exactly 30,000 lb is not over 30,000):

| Wind | Load | Result |
| --- | --- | --- |
| 55 mph or more | any load | No Travel |
| 45 to under 55 mph | over 30,000 lb | No Travel |
| 35 to under 45 mph | over 40,000 lb | Severe |

A checkpoint's level is the **highest** of its three hazards. A route's **risk miles** give each stretch of road the
weather of its nearest checkpoint (so uneven spacing cannot distort the result), and its **average risk** is the
distance-weighted mean of the 1 to 5 scores (Low 1 to No Travel 5). A checkpoint with no forecast is "not assessed":
it is never counted as Low and is left out of the average.

## Recommendation methodology

1. A route with **any** No Travel stretch is **unsafe** and is never recommended.
2. A route with **no forecast** anywhere along it is **not assessed** and is never recommended.
3. The rest are ranked by: fewest Severe miles, then fewest High miles, then lowest average risk, then shortest travel
   time. A full tie keeps the provider's order.
4. If every route is unsafe the answer is **No safe route**. If nothing can be recommended because forecasts are
   missing, the answer is **weather unavailable**.

The recommendation text names the deciding factor and says why any quicker route ranked lower. Where forecasts are
missing, the gaps are listed as caveats. The one choice the brief did not specify (ranking when some forecasts are
missing) is explained in [docs/methodology.md](docs/methodology.md#a-decision-beyond-the-brief-missing-weather-and-ranking).

## Known limitations

- **Not deployed**, so there is no hosted address and no production acceptance test.
- **Google was never run live in this repository's checks.** Routes and addresses were verified live with
  OpenRouteService; Google Routes and Geocoding are implemented and tested against Google's documented formats. The
  Google map, markers, heat circles and address suggestions have never been drawn with a real browser key, so those
  were tested only with the Maps library replaced by stand-ins.
- **Weather is a forecast,** from Open-Meteo's 10 m sustained wind (not gusts), at hourly resolution, up to about 16 days ahead.
- **The slider does not re-plan routes.** Travel times stay as planned; traffic at another hour is not modelled.
- **OpenRouteService has no traffic** and returns alternatives only under about 100 km. Its terms and attribution
  requirements could not be read, and the app shows no credit for it (see [docs/api-setup.md](docs/api-setup.md)).
- The forecast timeline is capped at **300 checkpoints** across all routes (use a longer interval for very long trips).
- The forecast cache is per server process (so production runs one Gunicorn worker).
- Map lines and markers cannot be reached by keyboard; the route cards and the checkpoint list do the same job and are
  fully keyboard accessible.
- The production bundle is about 650 kB (203 kB compressed), which triggers Vite's size warning.

The full list is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#5-known-gaps-and-limitations).

## Project status

Completed and checked on 2026-12-08: 946 backend tests, 413 frontend tests, Python lint, ESLint, Prettier,
TypeScript, Django checks and the production build all pass. The weather and OpenRouteService integrations were
run live, and the production build was driven in a real browser with no console errors and no automated
accessibility violations. **Not done:** deployment to Render and Vercel, the production acceptance test, and
any live run against Google. The full list, with the evidence for each item, is in
[docs/ASSESSMENT_READINESS.md](docs/ASSESSMENT_READINESS.md).
