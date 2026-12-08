# Assessment readiness

Where the project stands against the assessment, stated plainly. Every result below was produced on
**2026-12-08** on the final code. Nothing is estimated, and anything that could not be run says so.

## Verdict

The application is **complete and tested locally**. It has **not been deployed**, it has **not been run against
live Google** (routes, geocoding or the map), and no hosted acceptance test exists. Those three gaps need keys,
accounts or deployments that were not available here; the steps to close them are in
[DEPLOYMENT.md](DEPLOYMENT.md) and the [checklist at the end](#to-finish-before-submitting).

## Status at a glance

### Completed and verified

Each item was actually run, with the result recorded in [TESTING.md](TESTING.md).

- Backend: **946 tests pass** (no network, no `.env` needed); Python lint (Ruff) clean; Django system checks clean.
- Frontend: **413 tests pass** (33 files); ESLint, Prettier and strict TypeScript clean; production build succeeds.
- **Every risk boundary** the brief names is tested at the value just below, on, and just above the edge (wind, rain,
  snow, and the 30,000 and 40,000 lb load rules), through the real endpoint. Breaking a threshold on purpose makes
  a test fail.
- **Open-Meteo, live:** response shape, units, hour selection and the beyond-horizon case confirmed against real data.
- **OpenRouteService, live:** addresses and directions, three alternatives on a short trip, one on a long trip, the
  documented limit and error cases, and a missing or invalid key.
- **The whole analysis with real data and no stand-ins** (live OpenRouteService and live Open-Meteo): real addresses,
  real routes, forecast at each checkpoint's arrival hour, risk, recommendation (details below).
- **No repeated weather requests:** the same trip again, or with a different load, made no new Open-Meteo call; one
  forecast timeline is one call (outgoing requests were counted).
- **Real-browser check of the production build** (Edge via Playwright, real backend): no console errors, one analysis
  request and one timeline request per analysis and none from selecting, sliding or changing the heatmap layer, no
  automated accessibility violations (desktop and mobile), no mobile overflow, the error state, and card selection by
  click, Enter and Space.
- **Map code:** no listeners of its own; the library removes its overlays and listeners on unmount (checked in the
  installed version); the camera and route lines do not redraw when the slider moves (a test counts renders).
- **No secrets in the repository or the bundle:** the files git would commit were searched for the real key values and
  for key-shaped strings; the production bundle was searched for Google-key-shaped strings. None found (only fake
  placeholders used by tests). `.env` files and `.claude/` are git-ignored.
- **Backend production settings:** hosts, CORS, https flags, HSTS and log level, tested by starting Django in separate
  processes; `check --deploy` reports only four documented notes.
- **`render.yaml`** is valid YAML, its fields and the Python version format match Render's blueprint documentation, and
  `PORT`, `RENDER_EXTERNAL_HOSTNAME` and the free-plan sleep behaviour match Render's documentation.
- **Pushed to GitHub** (2026-12-08): `main`, five commits, 249 files, to the repository named in [GitHub](#github). The
  remote was checked first (the signed-in account owns it, it was empty). The only env files on GitHub are the two
  `.env.example` templates.
- **A fresh clone of the committed code** (no `.env`, no ignored files) passes the 946 backend tests and Ruff.

### Implemented but not verified

The code exists and is covered by tests with stand-ins, but it has not been run against the real thing.

| Item | What was done | What is missing |
| ---- | ------------- | --------------- |
| **Google Routes and Geocoding** (the default provider) | Requests and parsing tested against Google's documented formats and one documented real example | A run with a real Google server key: `python manage.py check_google_integration` |
| **The Google map** (route lines, A/B pins, risk markers, heat circles, camera, click selection) | Tested with the map library replaced by stand-ins; the page and everything outside the map was driven in a real browser | A real browser with a Google browser key. The map was never drawn on a real Google map here |
| **Address suggestions** (Places API (New)) | Tested with stand-ins; falls back to plain text when unavailable | A browser key with Places API (New) enabled |
| **Production server start** (`gunicorn` with `gunicorn.conf.py`) | Settings reviewed; Django part tested | Gunicorn does not run on Windows; not started anywhere |
| **Render blueprint and Vercel configuration** | Syntax and fields checked against Render's documentation; the frontend build runs locally | Never applied to a real Render or Vercel account |
| **HSTS header on Render** | Set up to be harmless if absent | Render's documentation does not say it forwards `X-Forwarded-Proto`; check after the first deploy |
| **Responsive layout on a real Google map** | Page layout checked at a mobile size (no overflow) | The map at a mobile size |
| **Provider timeouts and rate limits** | Simulated failures tested | Real 429 and timeout answers were not triggered |
| **Frontend from a fresh clone** (`npm ci`, tests, build) | The same code passes all of these in the working folder | The fresh-clone run was started and stopped before it finished, so it was not confirmed |

### Not completed

- **Deployment** to Render and Vercel (no accounts or access from this environment). No hosted address exists.
- **The hosted production acceptance test** (it needs the deployment).
- **Code coverage measurement.** No coverage figure is claimed.
- **Reading OpenRouteService's terms and attribution requirements** (the page could not be read). The app shows no credit for
  OpenRouteService or OpenStreetMap, which may be required if you use that provider for anything public.

## Requirements checklist

| Requirement | Status | Evidence |
| ----------- | ------ | -------- |
| Up to three alternative routes between two addresses | Verified live with OpenRouteService; Google **not verified** | Live run: 3 routes on a short trip; `test_route_alternatives_api` |
| Checkpoints every 10, 25 or 50 miles, with arrival time | Verified | `test_checkpoint_service`; live run |
| Weather (wind, rain, snow) at each checkpoint's **arrival** time | Verified live | Open-Meteo live checks; hour-selection tests |
| Unit conversion to mph and inches per hour | Verified | `test_units`; units checked in the live answer |
| Risk levels and thresholds, as specified | Verified | `test_assessment_boundaries` and the risk service tests |
| Load-weight rules (30,000 and 40,000 lb) | Verified | Boundary tests; strict "over" at exactly 30,000 and 40,000 |
| Risk miles, distance-weighted average risk | Verified | `test_route_risk_aggregation_service` |
| Recommendation (No Travel excluded, ranking order, No safe route) | Verified | `test_route_recommendation_service`; live run |
| Input validation and error handling | Verified | Serializer, API, upstream and exception tests |
| Dashboard: form, route cards, recommendation, checkpoint details | Verified (tests + real browser) | `DashboardPage.test.tsx`; browser audit |
| Interactive map with all routes and markers | Implemented, **not verified on a real map** | Stand-in tests only |
| Heatmap (wind, rain, snow) | Implemented, **not verified on a real map**; legend and data verified | Heatmap tests; browser audit of the controls |
| 0 to 48 hour forecast slider | Verified (data, state, one request); drawing on a real map **not verified** | Timeline tests; live timeline call; browser audit |
| Loading, error and empty states | Verified | `DashboardPage.test.tsx`; simulated 503 in the browser |
| Keyboard and screen-reader access | Verified by automated scan and a keyboard check of the cards; map lines and markers are **not** keyboard-reachable (the cards and list are) | axe-core: 0 violations |
| No API key exposed | Verified | Repository and bundle searches |
| Production configuration (hosts, CORS, https, logging, Gunicorn, no database) | Implemented; settings verified; Gunicorn and hosting **not verified** | `test_production_settings` |
| Deployed frontend and backend | **Not completed** | n/a |
| Documentation | Completed | README and the documents in `docs/` |

## Test results

| Suite | Result |
| ----- | ------ |
| Backend `python -m pytest` | **946 passed** |
| Backend `python -m ruff check .` | All checks passed |
| Backend `manage.py check` | No issues |
| Backend `manage.py check --deploy` (production settings) | 4 notes, all deliberate ([TESTING.md](TESTING.md#deployment-checks)) |
| Frontend `npm test` | **413 passed** (33 files) |
| Frontend `npm run lint`, `format:check`, `typecheck` | Clean |
| Frontend `npm run build` | Built, about 650 kB (203 kB gzipped); Vite's size warning only |

### Live end-to-end run (real data, no stand-ins)

Real `/api/routes/recommend/` through the real backend, with live OpenRouteService routing and live Open-Meteo weather,
2026-12-08, departing 2 hours after the run:

| Trip | Load | Result |
| ---- | ---- | ------ |
| Chicago, IL to Joliet, IL (25 mile interval) | 35,000 lb | HTTP 200 in 16.0 s. **3 routes**, 3 different shapes: 43.4 mi / 1.00 h, 48.9 mi / 1.06 h, 48.9 mi / 1.06 h; 2 checkpoints each, all with a forecast, all Low; route 1 recommended ("matches Route 2 on risk and is quicker"). Sample checkpoint: arrival 13:02 UTC, forecast hour 13:00 UTC, wind 10.5 mph, no rain or snow, Low |
| Dallas, TX to Houston, TX (50 mile interval) | 45,000 lb | HTTP 200 in 4.4 s. **1 route** (235.5 mi, 4.59 h, 5 checkpoints, all with a forecast, all Low) with the "only one route available" notice |

Things this run does **not** show: the two alternatives with the same length and road name differ only in their
drawn shape, so how different they look on a map was not seen; every checkpoint was Low, so higher levels and load
rules were verified only by tests (the weather on the day was calm); and the routes came from OpenRouteService, which
has no live traffic.

## Production acceptance test

The hosted test **was not run** (nothing is deployed). The same criteria checked as far as they could be locally, on
the production build against the real backend:

| Criterion | Local result (2026-12-08) | Hosted result |
| --------- | ------------------------- | ------------- |
| Real routes from a real provider | Yes (OpenRouteService) | Not run |
| Distinct alternatives | 3 different shapes on a short trip; one route on a long trip (provider limit, shown as a notice) | Not run |
| Weather at arrival time | Yes: forecast hour matched to arrival | Not run |
| Correct risk | Verified by tests; live data was all Low | Not run |
| Recommendation shown with a reason | Yes | Not run |
| Map shows all routes | **Not verified** (no Google browser key) | Not run |
| Interactive markers, heatmap, slider on the map | **Not verified on a real map**; slider and controls work in the browser | Not run |
| Desktop and mobile | Page checked on both, no overflow, no accessibility violations; map not shown | Not run |
| No exposed keys | Verified (repository and bundle) | Not run |
| API limitations documented | Yes ([README](../README.md#known-limitations), [api-setup.md](api-setup.md)) | n/a |

## Deployment status

| | |
| --- | --- |
| Backend (Render) | **Not deployed.** Configuration: [`render.yaml`](../render.yaml) |
| Frontend (Vercel) | **Not deployed.** Configuration: [`frontend/vercel.json`](../frontend/vercel.json) |
| **Hosted URL** | **None.** Do not quote one until you have deployed and opened it |

## GitHub

| | |
| --- | --- |
| Configured remote | `https://github.com/arifannosh/spotter-weather-aware-routing` |
| State | **Pushed** on 2026-12-08: branch `main`, five commits, 249 files. The repository is **public** |
| **GitHub URL for submission** | `https://github.com/arifannosh/spotter-weather-aware-routing` |

A public repository shows the author name and email from the local git configuration on every commit.

## Known limitations

Full list: [ARCHITECTURE.md](ARCHITECTURE.md#5-known-gaps-and-limitations) and the README's
[Known limitations](../README.md#known-limitations). The ones a reviewer should know first:

1. Not deployed; no hosted address.
2. Google (routes, geocoding, map) never run live in these checks.
3. OpenRouteService, the provider actually exercised live, has no traffic and returns alternatives only under about 100 km.
4. The slider re-reads weather for a later departure; it does not re-plan routes or traffic.
5. Weather is a forecast (hourly, 10 m sustained wind, up to about 16 days ahead), not an observation.
6. Free hosting tiers sleep when idle and are described by Render as not for production use.

## Loom checklist

Script: [LOOM_SCRIPT.md](LOOM_SCRIPT.md) (8 minutes, seven segments).

- [ ] Both servers running; Backend status says Online
- [ ] Routing provider chosen, and you know what it can and cannot show (short trip if OpenRouteService)
- [ ] Google browser key set and the map actually draws (otherwise segment 5 cannot be recorded as written)
- [ ] One dry run of the exact trip, so the wait time and the result are known
- [ ] Terminals ready: `python -m pytest` (946 passed), `npm test` (413 passed)
- [ ] GitHub repository page open (`https://github.com/arifannosh/spotter-weather-aware-routing`)
- [ ] Hosted address filled in **only if you deployed and tested it**; otherwise use the "not deployed" wording in the script
- [ ] Nothing on screen shows a key, `.env` file or address you do not want public

## To finish before submitting

1. Run `python manage.py check_google_integration` with your Google server key (or decide to submit with OpenRouteService
   as the demonstrated provider, and say so).
2. Set the Google browser key, load the dashboard, and look at the map, markers, heatmap and slider on it. Fix anything
   that looks wrong, and update the "not verified" rows above.
3. Deploy by following [DEPLOYMENT.md](DEPLOYMENT.md) and run the [acceptance test](DEPLOYMENT.md#acceptance-test). Record
   the hosted address and the result here.
4. Record the Loom.
