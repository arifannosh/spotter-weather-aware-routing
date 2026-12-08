# Loom walkthrough script (8 minutes)

How to use this file: **"Say"** is what to read aloud (about 2.3 words a second, so each block fits its time
slot with room for clicks and loading). **"Do"** is what to click, in order, using the real labels on the
screen. **"Why it matters"** is the engineering decision to name while the screen is doing something.
Text in `[square brackets]` is yours to fill in.

| Time        | Segment                         |
| ----------- | ------------------------------- |
| 00:00–00:45 | 1. Introduction                 |
| 00:45–02:00 | 2. Trip planning                |
| 02:00–03:15 | 3. Route comparison             |
| 03:15–04:30 | 4. Weather and risk engine      |
| 04:30–05:45 | 5. Interactive map and heatmap  |
| 05:45–07:15 | 6. Technical architecture       |
| 07:15–08:00 | 7. Testing and closing          |

## Before you press record

Do these first, off camera. Each one removes a way for the recording to go wrong or to say something untrue.

1. **Choose the routing provider and say which one you used.**
   - With a Google server key in `backend/.env` (`ROUTING_PROVIDER=google`, the default): any real US trip works.
   - With OpenRouteService (`ROUTING_PROVIDER=openrouteservice`): use a **short trip**, because alternatives are only
     returned under about 100 km. `Chicago, IL` to `Joliet, IL` returned three different routes on 2026-12-08;
     `Dallas, TX` to `Houston, TX` returned one. A one-route result makes segment 3 empty.
2. **The map needs the Google browser key** (`VITE_GOOGLE_MAPS_API_KEY` in `frontend/.env`, with the Maps JavaScript
   API enabled). Without it the map area shows setup help and segment 5 cannot be recorded as written. This was the
   case in the checks behind this repository: the map was never drawn on a real Google map (see
   [ASSESSMENT_READINESS.md](ASSESSMENT_READINESS.md)). Test it before recording.
3. **Start both servers** (commands in the [README](../README.md#local-setup)) and open `http://localhost:5173`.
   The "Backend status" card should say **Online**.
4. **Do one dry run of your exact trip.** Live weather changes by the hour, so you cannot know in advance whether the
   route will show Moderate, High or Severe stretches. Do not promise any particular colour; describe what is on
   screen. The first analysis can take **10 to 20 seconds** (16 seconds with OpenRouteService on 2026-12-08), so plan
   to talk through the wait.
5. **Terminals ready for segment 7:** one in `backend/` with the virtual environment active, one in `frontend/`.
6. **Open in tabs:** [ARCHITECTURE.md](ARCHITECTURE.md), [methodology.md](methodology.md), and
   `backend/tests/risk/test_assessment_boundaries.py` (for the load rules fallback in segment 4).
7. **Set the departure** to a time inside the next day or two. The weather provider has a forecast about 16 days
   ahead, but the slider (0 to 48 hours later) is most convincing when the trip is soon.
8. Fill in the two placeholders at the end of segment 7: the GitHub address and, **only if you have actually deployed**,
   the hosted address. Neither exists until you create it (see [DEPLOYMENT.md](DEPLOYMENT.md)).

---

## 1. Introduction (00:00–00:45)

**On screen:** the dashboard, freshly loaded, empty state. The "Backend status" card shows Online.

**Say:**
> Hi, I'm [your name]. This is Weather-Aware Truck Routing, a full-stack app I built for the Spotter assessment.
> A dispatcher enters a trip, a truck load weight and a departure time. The app finds up to three driving routes,
> places checkpoints along each one, looks up the forecast for the moment the truck will actually reach each
> checkpoint, scores the weather risk, and recommends one route. It then shows everything on a map, with a heatmap
> and a slider that moves the departure up to 48 hours later. The frontend is React and TypeScript, the backend is
> Django, and the weather comes from Open-Meteo. I'll go through the demo first, then how it's built.

**Do:** nothing yet. Point at the sidebar form and the empty map area while you speak.

---

## 2. Trip planning (00:45–02:00)

**Do, in order:**

1. Click **Origin** and type the start address. If the Google browser key also allows the Places API (New), suggestions
   appear as you type; pick one. Without that, type the full address, which is fine.
2. Click **Destination** and enter the end address.
3. Set **Departure date** and **Departure time**.
4. Type a **Load weight** in pounds (for example `35000`). Point out it is required and has no default.
5. Under **Checkpoint interval**, show the three choices (10, 25 or 50 miles) and pick 25.
6. Click **Generate routes**. Keep talking while it loads; the status in the header changes to "Analysing routes…".

**Say:**
> The form takes the five inputs that matter: origin, destination, departure, load weight and how often to check the
> weather. Load weight is required and I deliberately never default it. A default, like an empty truck, would quietly
> change the safety result for someone who forgot the field. The interval is 10, 25 or 50 miles. Pressing Generate
> routes sends one request to the backend. The backend geocodes both addresses, asks the routing provider for
> alternatives, places checkpoints along each route, fetches the weather in one batched call, and scores everything.
> The browser never talks to the routing or weather providers directly, so the routing key stays on the server.

**Why it matters:** validation happens in two places on purpose: the form checks the obvious mistakes immediately,
and the backend validates everything again, because the API must not trust any client. One request does the whole
analysis, so the page never shows half a result.

---

## 3. Route comparison (02:00–03:15)

**On screen:** the results have arrived.

**Do, in order:**

1. Point at the **recommended route** banner at the top: distance, travel time, arrival, average risk, highest risk on
   the route, and the sentence explaining the choice.
2. Scroll to the **route comparison cards**. Point at distance, travel time, miles at each risk level, average risk and
   the status on each card.
3. Click a different route's card. Show that it becomes the selected route (the map and the checkpoint list follow it).
4. If a notice banner is showing (for example that the provider returned fewer than three routes, or, with
   OpenRouteService, that there is no live traffic), read it aloud. Do not skip it.

**Say:**
> This is the recommendation, with its reason in plain words. Below it, each route is a card: distance, travel time,
> how many miles are at each risk level, and the average risk. The rules for choosing are written down and tested.
> A route with any No Travel stretch is never recommended. Among the rest, the ranking looks at the fewest Severe
> miles first, then the fewest High miles, then the lowest distance-weighted average risk, and only then the shortest
> travel time. So the app will recommend a slower route if it is meaningfully safer, and it tells you why, including
> why a faster route ranked lower. Notice it never calls a route "safe". It says recommended, because even the best
> option can include Moderate or High stretches.

**Why it matters:** risk is measured in **miles**, not checkpoint counts. Each stretch of road takes the weather of its
nearest checkpoint, so uneven spacing cannot distort the result. If a forecast is missing, that stretch is reported
as "unknown", never counted as Low, and a route with no forecast cannot win.

---

## 4. Weather and risk engine (03:15–04:30)

**Do, in order:**

1. In the **checkpoint list**, click a checkpoint. The **Checkpoint details** panel shows distance from origin,
   estimated arrival, wind, rain and snow, the risk of each hazard, the overall risk and why.
2. Point at the line "Forecast for the hour at …" under the readings, next to the estimated arrival, to show the
   weather is for the arrival hour, not for now.
3. Pick a checkpoint with the highest risk on the route if there is a stretch above Low, and read its explanation.
4. **Load weight.** Pick one branch:
   - **If a checkpoint has wind of 35 mph or more:** change the **Load weight** (for example from 20,000 to 45,000
     lb), click **Generate routes** again, and point at how the same checkpoint's overall risk moves up and the
     explanation names the load rule. Only do this if you saw it work in the dry run.
   - **Otherwise (calm weather, the usual case):** say so, then open
     `backend/tests/risk/test_assessment_boundaries.py` and scroll to the load cases to show the rules being exercised
     at exactly 30,000, just over 30,000, 40,000 and just over 40,000 lb.

**Say:**
> For each checkpoint the app gets wind, rain and snow for the forecast hour closest to when the truck will arrive,
> not the weather right now. Each hazard gets its own level from Low to No Travel, using thresholds from the brief,
> and the checkpoint takes the highest. Load weight adds rules on top, for wind only. Wind of 55 or more is No Travel
> for any load. From 45 up to 55, a load over 30,000 pounds is No Travel. From 35 up to 45, a load over 40,000 is
> Severe. These can only raise a level, never lower it, and "over" is strict, so exactly 30,000 pounds is not over.
> When a load rule changes the result, the explanation says so, so the effect of load is never hidden. And if there
> is no forecast, the checkpoint shows grey, "No forecast", never green.

**Why it matters:** the thresholds and load rules are **tables of data**, not nested `if` statements, so a reviewer can
check each line against the brief. Wind, rain and snow thresholds are tested at the value just below, exactly on, and
just above every edge, including 1.00 in/h of rain and 3.0 in/h of snow, which are still Severe.

---

## 5. Interactive map and heatmap (04:30–05:45)

**Do, in order:**

1. Show the **map**: every route in its own colour, the selected one thicker, A and B at the ends, round risk markers
   on the selected route.
2. Click a **route line** on the map, then a **checkpoint marker**. The details panel follows.
3. Under the **Heatmap layer** control, switch between **Wind**, **Rain** and **Snow**. Point at the legend: ranges in
   words and a count of checkpoints at each level.
4. Drag the **"Hours after the planned departure"** slider forward, for example to 12 and then 24 hours. Show the
   markers, circle colours, risk numbers, the header status and possibly the recommendation changing together.
5. Click **Back to planned departure**.

**Say:**
> The map shows all the routes at once, with the selected route highlighted and risk markers on it. Each marker is
> a real checkpoint; click one and the details follow. The heatmap is made of circles at those same checkpoints,
> coloured by risk, not a smoothed gradient, so it never invents weather between points where nobody measured it.
> The legend gives the thresholds and counts in words, so colour is never the only signal. The slider moves the
> departure later by up to 48 hours and re-assesses the whole trip as if the truck left then: arrival times, weather,
> risk, route status and the recommendation all update together. All 49 hours come from a single request made when
> the results load, so dragging is instant. One honest limit, which the screen also states: the slider re-reads the
> weather only. It does not re-ask the routing provider for travel times, so traffic at a different hour is not
> modelled.

**Why it matters:** route lines, end pins and the camera ignore the slider, so moving it redraws only the markers and
the circles whose colour changed, not the map. When a forecast does not exist for a later hour, the app shows "No
forecast" rather than guessing.

---

## 6. Technical architecture (05:45–07:15)

**Do:** open [ARCHITECTURE.md](ARCHITECTURE.md) and show the system diagram, then the backend layering table.
Optionally flip to the folder tree in the [README](../README.md#folder-structure).

**Say:**
> The frontend is React 19 and TypeScript on Vite, with Material UI and the Google Maps JavaScript API through the
> vis.gl React library. The backend is Django REST Framework with no database, because the service is a stateless
> analysis layer. Each backend app is layered: views handle HTTP, serializers validate, services hold the logic, and
> only one small client class is allowed to touch the network, which gives every provider the same timeout and error
> handling. Routing goes through one of two interchangeable providers: Google Routes and Geocoding as the default,
> and an optional free OpenRouteService provider I added so the app can be tried without a Google key. Weather comes
> from Open-Meteo, which needs no key. Weather is fetched in one batched call per request and each forecast is
> cached for half an hour per place, so repeating a trip does not repeat the call. I counted the outgoing calls
> against the live service to check that.
> The recommendation is the ranking I described earlier: exclude No Travel, then fewest Severe miles, fewest High
> miles, lowest average risk, then travel time. The API keys never reach the browser, except the Maps key, which has
> to be public and is restricted by website.

**Do not say:** anything that implies Google Routes or the Google map were exercised live unless you ran
`python manage.py check_google_integration` successfully and saw the map yourself before recording.
See "What you can and cannot say" below.

**Why it matters (pick two or three to say aloud):**

- The risk rules are written once and used by both the one-call analysis endpoint and every step of the slider's
  timeline, so a shifted hour can never be judged by different rules than the planned one. A test compares them.
- Missing data is a state of its own and is never turned into a number.
- Provider failure fails the whole weather request, because a partial answer could make a route look safer than it was
  checked to be.
- The provider is a setting, and the app never silently falls back from one to the other.

---

## 7. Testing and closing (07:15–08:00)

**Do, in order:**

1. In the `backend/` terminal, run `python -m pytest` and let it finish. Expect **946 passed** (about 6 seconds).
   Then `python -m ruff check .` (**All checks passed!**).
2. In the `frontend/` terminal, run `npm test`. Expect **413 passed** across 33 files (about 35 seconds; start it
   before you speak and let it run).
3. Show the GitHub repository page: `[GitHub repository address, once you have pushed]`.
4. **If you have deployed:** show `[hosted address]` and run one trip on it. **If you have not:** use the second
   "Say" block below.

**Say (tests):**
> The backend has 946 automated tests and the frontend has 413. They cover every threshold edge for wind, rain and
> snow, the load rules at exactly 30,000 and 40,000 pounds, unit conversion, forecast hour selection, risk miles,
> ranking, validation and error handling. Outside calls are replaced with realistic stand-ins in tests, so the suite
> runs offline in seconds, and I separately ran the weather and routing code against the live services.

**Say, if deployed:**
> The app is live here, and this is the same trip running on the hosted version.

**Say, if not deployed:**
> It isn't deployed yet. The repository includes the Render and Vercel configuration and step-by-step instructions,
> but I haven't run them, so I won't claim a hosted version. Everything you saw ran locally against the live weather
> service.

**Say (close):**
> The code is on GitHub at [address], with a README, an architecture document, a methodology document that explains
> every risk rule, and a testing document. Thanks for watching.

---

## What you can and cannot say

| You can say                                                                                                | Only say it if…                                                              | Do not say                                                      |
| ---------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | --------------------------------------------------------------- |
| 946 backend and 413 frontend tests pass; lint, type check and production build are clean (2026-12-08).     |                                                                              | "100% coverage" (coverage was not measured)                     |
| Weather comes from Open-Meteo, for the forecast hour closest to each checkpoint's arrival, checked live.   |                                                                              | "real-time weather" (it is an hourly forecast)                  |
| Routes and addresses worked live through OpenRouteService.                                                 | you used that provider in the recording                                      | "traffic-aware" while using OpenRouteService (it has none)      |
| Google Routes and Geocoding are the default provider and are implemented and tested against Google's documented formats. |                                                                | "verified against live Google" unless you ran the check command |
| The map, markers, heatmap and slider work on a real map.                                                   | you see them working with your own Google browser key                        | the same, if the map area showed the "set up the map" message   |
| The app is deployed.                                                                                       | it is actually deployed and you ran a trip on it                             | any hosted address you have not opened yourself                 |
| The recommendation is the best available option.                                                           |                                                                              | "safe route" (the app never says safe)                          |
| The slider re-reads weather for a later departure.                                                         |                                                                              | "re-plans routes" or "updates traffic" for later hours          |
| Accessibility was checked with an automated tool (0 violations on the page, desktop and mobile).           |                                                                              | "fully accessible" (the map's own lines and markers are not keyboard reachable) |

## If something goes wrong on camera

- **The analysis fails:** the header shows "Analysis failed" and an error message with a plain reason. Say what it
  says; do not retry silently. A provider timeout or rate limit is a real, documented outcome.
- **No Travel on every route:** the app shows **No safe route** and recommends nothing. That is a correct result,
  and a good thing to show if it happens.
- **A checkpoint shows "No forecast":** the forecast does not cover that hour. Say so; it is deliberate.
- **The map shows setup help:** the browser key is missing or not allowed for this address. Skip to the cards and
  checkpoint list, say the map needs the key, and move on.
- **Running short on time:** cut the second route click in segment 3, the Rain and Snow layers in segment 5, and the
  decision list in segment 6, in that order.
