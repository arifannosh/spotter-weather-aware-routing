# API setup

The application uses three external services. Google needs keys. OpenRouteService is an optional free
alternative to Google for routing and addresses (section 5). Open-Meteo needs no key.

| Service | Used for | Key | Where the key goes |
| --- | --- | --- | --- |
| Google Geocoding API | Address to coordinates | server key | `backend/.env` |
| Google Routes API | Driving routes and alternatives | server key | `backend/.env` |
| Google Maps JavaScript API | Drawing the map in the browser | browser key | `frontend/.env` |
| Open-Meteo Forecast API | Hourly weather | none | n/a |
| OpenRouteService (optional) | Routes and address lookup, instead of Google's two server APIs | server key | `backend/.env` |

Put keys straight into the `.env` files. Do not paste them into chat, tickets or commits.

## 1. Google Cloud

1. Create or choose a Google Cloud project and **enable billing**. The Google APIs below do not work
   without it, even when your usage stays inside any free allowance.
2. Enable these APIs for the project: **Routes API**, **Geocoding API**, **Maps JavaScript API**.
   Optional: **Places API (New)**, which the dashboard's address suggestions use. Without it everything
   still works and the address boxes are plain text (the backend geocodes whatever is typed).
3. Create **two** API keys (Credentials page):

   | Key | API restriction | Application restriction | Goes in |
   | --- | --- | --- | --- |
   | Server key | Routes API + Geocoding API only | Your server's IP address once deployed (for local use, restriction by IP is usually impractical) | `GOOGLE_ROUTES_API_KEY` in `backend/.env` |
   | Browser key | Maps JavaScript API (add Places API (New) for address suggestions) | HTTP referrers, e.g. `http://localhost:5173/*` | `VITE_GOOGLE_MAPS_API_KEY` in `frontend/.env` |

   The server key is never sent to the browser. The Geocoding API (v3) only accepts its key as a URL
   query parameter, so the backend never logs request URLs or upstream error text (see
   [ARCHITECTURE.md](ARCHITECTURE.md)).

   One server key serves both Google APIs. To use a separate geocoding key, set
   `GOOGLE_GEOCODING_API_KEY`.

4. **Map ID (optional).** The risk markers are advanced markers, which need a map ID. The dashboard
   uses Google's `DEMO_MAP_ID` unless you set `VITE_GOOGLE_MAPS_MAP_ID`. To style the map yourself,
   create a map ID under *Google Maps Platform > Map Management* (type: JavaScript, vector or raster)
   and put it in `frontend/.env`. A map ID is not a secret.

## 2. Verify the Google integration (live)

After adding the server key, run:

```powershell
cd backend
python manage.py check_google_integration
python manage.py check_google_integration --origin "Chicago, IL" --destination "Denver, CO" --interval 50
```

This makes one real geocoding call per address and one real Routes call, then prints how many routes
came back, their lengths, checkpoint counts and the arrival-time method. It never prints the key.
Until you have run it with a real key, the Google integration is **tested only against the documented
response formats, not against live Google responses**.

## 3. Cost notes

* Routes requests use `TRAFFIC_AWARE` so durations reflect traffic at the departure time. Google bills
  traffic-aware requests at a higher tier than basic ones. Each trip plan makes **two geocoding calls and
  one Routes call**, regardless of checkpoint interval.
* Check current prices on Google's pricing page; this project does not hard-code any.

## 4. Open-Meteo

* No key is needed for the free API, which is licensed for **non-commercial use only**.
* Check it works from your machine: `python manage.py check_weather_integration` (run from `backend/`).
  It needs internet access only. It fetches real forecasts for three cities at +3, +24 and +100 hours,
  prints the hourly timestamp chosen for each, and shows that a +20 day arrival is reported as
  unavailable rather than guessed.
* Documented limits: 600 calls per minute, 5,000 per hour, 10,000 per day. A request for several
  locations is charged per location (observed: a two-location request cost 2 of the 600 per-minute units).
* The data is licensed CC BY 4.0, so **the app must credit Open-Meteo** wherever weather is shown. The
  dashboard footer does this.
* The forecast slider's timeline (`/api/routes/forecast-timeline/`) asks for every checkpoint's location
  once, for all 49 departure shifts together. Locations are charged individually, so a trip with 120
  distinct ~1 km cells counts as about 120 of the 600 per-minute units (the forecast cache makes a repeat
  within 30 minutes free). A 300 checkpoint trip can use half the per-minute budget in one request.
  The timeline makes no Google calls.

## 5. OpenRouteService (optional, free, for trying the app without a Google key)

Google is the default and the intended provider. OpenRouteService (ORS) exists so you can see the
whole flow working with a free key. It replaces **only** Google Geocoding and Google Routes. The map in
the browser still needs the Google Maps browser key (section 1); without it the page works and the map
area explains why it is off.

### Set it up

1. Create a free account and API key on the OpenRouteService site (openrouteservice.org, "Sign up").
   Each key belongs to one person. Keep it server-side only.
2. Put it straight into `backend/.env` (never in chat, tickets or commits):

   ```
   ROUTING_PROVIDER=openrouteservice
   OPENROUTESERVICE_API_KEY=your-key-here
   ```

3. Restart the backend, then check it with real calls:

   ```powershell
   cd backend
   python manage.py check_openrouteservice_integration
   python manage.py check_openrouteservice_integration --origin "Chicago, IL" --destination "Joliet, IL"
   ```

   The first trip is longer than 100 km, so **one** route is expected. The second is short, so up to three
   come back. The command prints the routes found, the notices and the arrival-time method, and never
   prints the key. A request for three alternatives takes about 9 to 10 seconds on the hosted service
   (one route takes under a second), so a short trip's plan is slower than a long one.

To go back to Google, remove `ROUTING_PROVIDER` (or set it to `google`). The app never falls back from one
provider to the other on its own: a missing ORS key while ORS is selected gives
`503 service_not_configured`, even if a Google key exists.

### What is different from Google (and shown to the user)

| | Google | OpenRouteService |
| --- | --- | --- |
| Traffic | Traffic-aware arrival times | **None.** Typical road speeds. Departure time does not change the route or the times |
| Alternative routes | Up to three, where Google offers them | Only on trips under about 100 km of road (a hosted limit). Longer trips return **one** route |
| Vehicle | Standard driving | `driving-hgv` (heavy goods vehicle roads) with **no** weight, height or length limits, because the app does not collect vehicle dimensions. Not a permit-checked truck route |
| Address matching | Google Geocoding | ORS's Pelias-based search. A fallback match (coarser than what was typed) is flagged as a partial match |
| Longest trip | No limit set by this app | 6,000 km (hosted limit) |

Whenever ORS is the provider the dashboard shows a notice saying the routes come from OpenRouteService, a
free test provider, that there is no live traffic, and that alternatives exist only for trips under about
100 km. A single route is recommended as "the only route available"; the app does not invent alternatives.

### Limits and terms to check yourself

* **Quota.** At the time of writing the free plan allows about 2,000 directions requests a day and 40 a
  minute, and the daily limit answers HTTP 403 (which looks like an invalid key). Geocoding has its own,
  separately published quota. Each trip plan makes two address lookups and one directions call (two if
  the first is refused for asking for alternatives on a long trip). Check ORS's current figures.
* **Host.** The service moved to `api.heigit.org`. The old `api.openrouteservice.org` host answers
  HTTP 410 and is not used.
* **Attribution and terms.** ORS data comes from OpenStreetMap contributors and ORS has terms of use of
  its own. **This app does not display an ORS or OpenStreetMap credit.** The terms page now lives at
  `https://account.heigit.org/info/tos` and its text could not be read while building this (it loads
  through JavaScript). ORS's geocoding answers point to
  `https://openrouteservice.org/terms-of-service/#attribution-geocode` for their attribution rule. Read
  them, and add the credit they require before using ORS output in anything public.
* **Address search has no country limit.** Pelias can match odd text to a place anywhere (a made-up phrase
  matched a place in another country). The dashboard shows the address that was used and flags coarse
  matches, so check it. Restricting to the US would be a small change (`boundary.country`), not made
  because it was not asked for.
* **What was checked live** (2026-12-08, with a real free key):
  * Chicago to Indianapolis: address lookups, one route of 186 miles, arrival times from steps.
  * Chicago to Joliet: three routes, all with step-level arrival times.
  * A request for alternatives on a long trip: HTTP 400, error code 2004, "approximated route distance must
    not be greater than 100000.0 meters". This is the refusal the app retries without alternatives.
  * A point that is not near a road: HTTP 404, error code 2010 (reported as "no drivable route").
  * An address search with no match: HTTP 200 with an empty `features` list. A coarse match (a street that
    does not exist in a named city) came back with `match_type` `fallback` and is flagged as partial.
  * No key: HTTP 401. Invalid key: HTTP 403.
  * Step `way_points` read as inclusive indexes into the route geometry gave step-level timing on every
    route, and the app's own check (step lengths against the drawn geometry, 5%) accepted them. That is
    consistent with the reading, not proof of it.

  **Not checked live:** error 2009 (route not found), the 429 per-minute limit, the exact 403 reply when the
  daily quota is used up, and timeouts.
