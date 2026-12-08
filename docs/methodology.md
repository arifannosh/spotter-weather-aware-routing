# Methodology

How the numbers are produced. Sections are added as each phase lands.

## 1. Routes and checkpoints (Phase 2)

### Routes

* Origin and destination are geocoded (Google Geocoding API). The first result is used. A
  `partial_match` result is still used but flagged in the response so the UI can say so.
* One Routes API call (`DRIVE`, `TRAFFIC_AWARE`, `computeAlternativeRoutes`) returns the default route
  plus whatever alternatives Google offers. The count is not controllable.
* At most **three** routes are returned. Routes with identical geometry are merged. If Google returns
  fewer than three, the response contains fewer and a `notices` entry says so. **No route is ever
  invented.** `returned_route_count` always matches `routes.length`.
* Routes are standard driving routes. Google's truck mode (with vehicle height and weight limits) is a
  higher billing tier and is not used. Truck load weight affects the **risk** rules (Phase 4), not routing.

### When the provider is OpenRouteService

Set `ROUTING_PROVIDER=openrouteservice` to use OpenRouteService (ORS) instead of Google for geocoding and
routing (setup in [api-setup.md](api-setup.md)). Everything after the routes come back (checkpoints,
weather, risk, recommendation, slider, heatmap) is the same code. What changes:

* **No traffic.** ORS durations are typical road-speed estimates, so every duration is a "static" duration
  and the departure time does not affect the route or its times. The dashboard says so.
* **Alternatives only on short trips.** The hosted service refuses alternative routes beyond about 100 km of
  road. For a trip whose straight-line distance is over 70 km only one route is requested; for a shorter one
  three are requested, and if ORS refuses (error 2004) the request is repeated once for one route. A long
  trip therefore returns **one** route and a notice, and that route is recommended as "the only route
  available". No alternatives are invented. The request for three alternatives took 9 to 10 seconds in live
  checks (one route takes under a second), so that request alone is given a 30 second timeout.
* **Heavy goods vehicle roads, no limits.** The `driving-hgv` profile is used without weight, height or
  length restrictions, because the app does not collect vehicle dimensions. Load weight still only affects
  the risk rules.
* **Arrival times from steps.** Each ORS step carries its own distance and duration and a pair of indexes
  into the route geometry. Steps become checkpoint segments exactly as Google's do (the traffic scaling
  factor is 1 because step durations already add up to the leg's). If a step's indexes are invalid, or the
  drawn step lengths disagree with the stated distances by more than 5%, the steps of that leg are
  discarded and the leg's own distance and duration are used (`eta_method` `legs`).
* **Addresses.** ORS's geocoder takes the first result. A match coarser than what was typed (Pelias
  `match_type` of `fallback`) is flagged as a partial match.

### Departure time

* The departure must be no more than 5 minutes in the past and no more than 16 days ahead (the
  weather forecast horizon).
* A departure that is now, or already passed, means "depart now": no departure time is sent to Google
  (it rejects past times for driving) and arrival times are measured from the current time.
* A departure more than 2 minutes in the future is sent to Google so traffic is estimated for that time.

### Checkpoints

* One checkpoint every N miles from the origin (N is 10, 25 or 50): at N, 2N, 3N, and so on.
* The destination is always the **last** checkpoint. The origin is not a checkpoint.
* No duplicates: if the route length is within 0.01 mile of a multiple of N (for example exactly 300
  miles with N = 25), the multiple is dropped and the destination takes its place.
* Each checkpoint has: id (`route-1-cp-3`), route id, latitude, longitude, distance from origin (miles),
  distance to the next checkpoint (miles, `null` for the last one), and estimated arrival time.
* Position: the checkpoint's distance is located on the route geometry (the road path), by proportional
  distance within the step that contains it.

### Estimated arrival time

Arrival time = departure time + elapsed travel time at the checkpoint's distance. Elapsed time uses the
most detailed data Google returned:

1. **Steps** (most precise). Each step has a length and a static (no-traffic) duration. Google gives only
   *legs* a traffic-aware duration, so within each leg every step duration is multiplied by
   `leg duration / sum of step durations`. The result keeps the relative speeds of the steps (highway
   against city streets) while the leg total includes expected traffic. Time inside a step is
   interpolated by distance.
2. **Legs**, when step detail is missing or unusable (a step without a duration or geometry).
3. **Whole route**, a single average speed, only when no leg or step data is usable.

If leg or step lengths disagree with the route total by more than 5%, the detail is treated as
incomplete and the next level down is used. Each route reports which method was used (`eta_method`:
`steps`, `legs`, `route` or `mixed`) so the precision is never hidden.

Limits of this approach: speed is constant within a step; the traffic scaling is uniform across a leg;
traffic is as Google predicts for the departure time and is not updated during a long trip.

## 2. Weather at each checkpoint (Phase 3)

The question answered is: **what will the weather be when the truck gets there?** Every value is taken
from the forecast for the checkpoint's estimated arrival time. The time the request was made plays no
part, and current conditions are never used as a stand-in.

### Source and request

* Open-Meteo hourly forecast, variables `wind_speed_10m`, `rain`, `showers` and `snowfall`.
* Units are requested explicitly (km/h, mm, mm, cm) and the units in the response are **checked**. If the
  provider ever answered in different units the call fails (502) instead of converting wrongly.
* Times are requested as UTC epoch seconds (`timeformat=unixtime`, `timezone=GMT`). All matching is done
  on UTC instants, so time zones and daylight saving cannot shift an arrival to the wrong hour. An
  arrival time sent with any offset is accepted; one without an offset is read as UTC.

### Which forecast hour is used

* For each checkpoint the hourly timestamp **closest** to its arrival time is used (so at most 30
  minutes of time error).
* An exact tie (arrival at :30) goes to the **later** hour. Open-Meteo precipitation and snowfall are
  totals for the hour *ending* at the timestamp, so the later timestamp is the hour that contains the
  arrival.
* The forecast window starts at 00:00 UTC today and runs through the end of the day of the latest arrival
  plus one hour, capped at the provider's 16 days. The extra hour means an arrival at 23:40 still has a
  nearest hour on the far side of midnight.
* An arrival more than 30 minutes beyond the last forecast hour is `beyond_forecast_horizon`; one more
  than 30 minutes before the first is `before_forecast_window`. These are reported as unavailable. The
  last value is **not** repeated to fill the gap.

### Units and conversions

| Output | From | Rule |
| --- | --- | --- |
| `wind_mph` | `wind_speed_10m` (km/h) | divide by 1.609344 |
| `rain_inches_per_hour` | `rain` + `showers` (mm) | divide the sum by 25.4 |
| `snow_inches_per_hour` | `snowfall` (cm) | divide by 2.54 |

* Hourly totals are used as "per hour" rates: a total for one hour *is* inches per hour.
* **Rain is `rain + showers`, not `precipitation`.** Open-Meteo's total `precipitation` also contains the
  water equivalent of snow, so using it would count snowfall as rain as well.
* `snowfall` is the depth of fresh snow in cm (not water equivalent). The risk thresholds in the brief
  are in inches of snow per hour, which is what this gives.
* Each result is rounded once, to 3 decimals. What the API returns is therefore exactly what the risk
  engine will classify. Rounding cannot move a reading across a threshold for any value the provider can
  send: a test checks every value on Open-Meteo's reporting grid (0.1 km/h, 0.1 mm and a conservative
  0.01 cm) against every wind, rain and snow threshold.

### Missing or unusable data

* A forecast hour with a missing (`null`), non-finite or negative value for any of the four variables
  makes that checkpoint `unavailable` with reason `missing_data` and all weather values `null`.
  A missing value is **never** treated as 0, and a neighbouring hour is never borrowed.
* Unavailable checkpoints do not fail the request; the response is `200` and counts them in
  `unavailable_count`. How the risk engine treats them is defined in Phase 4.
* If the provider itself fails (timeout 504, rate limit 503, other error or unreadable answer 502), the
  whole request fails. No partial or guessed result is returned.

### Batching and caching

* Checkpoints are grouped by location. Coordinates are snapped to a 2-decimal grid (about 1 km), one forecast
  is fetched per distinct cell however many checkpoints share it, and up to 50 cells go in one provider
  request. The snapped point is what is sent, so a location can be off by up to about half a cell.
* The forecast for each cell is cached (Django cache, default in-process) for `WEATHER_CACHE_TTL_SECONDS`
  (default 30 minutes). The entry remembers how far ahead it reaches, so a later request that needs more
  days is refetched rather than answered with a truncated forecast. A cache failure counts as a miss and
  never fails a request.
* The default cache lives inside one server process. With several workers each has its own cache, which
  is correct but less efficient. A shared cache (Redis, for example) is configuration only.

### Limits

* Wind is the 10 m **sustained** speed. Gusts (`wind_gusts_10m`) are not requested; the brief's wind
  thresholds say "wind", and gusts could be materially higher. Switching is a one-line change plus a
  decision about which the thresholds mean.
* Forecast skill falls with lead time and no confidence is reported. A trip 10 days out is shown with the
  same precision as one tomorrow.
* Open-Meteo's free tier is for non-commercial use, has per-minute, hourly and daily call limits, and
  requires attribution (CC BY 4.0); the API response carries the attribution for the UI to display.
* The rate-limit detection (an exhausted limit answers HTTP 400 with the word "limit" in its reason) follows
  Open-Meteo's documentation. It has not been triggered against the live service.

## 3. Weather risk (Phase 4)

### Levels and score

Five levels, in order: **Low, Moderate, High, Severe, No Travel**. Each has an ordinal score used for
averaging: Low 1, Moderate 2, High 3, Severe 4, No Travel 5.

### Thresholds

Wind, rain and snow are classified separately. Ranges are applied to the real, continuous value, so
"25 to 34 mph" means 25 mph up to but not including 35 mph.

| Level | Wind (mph) | Rain (in/h) | Snow (in/h) |
| --- | --- | --- | --- |
| Low | under 25 | under 0.10 | under 0.5 |
| Moderate | 25 to under 35 | 0.10 to under 0.25 | 0.5 to under 1.0 |
| High | 35 to under 45 | 0.25 to under 0.50 | 1.0 to under 2.0 |
| Severe | 45 to under 55 | 0.50 to 1.00 | 2.0 to 3.0 |
| No Travel | 55 or more | over 1.00 | over 3.0 |

The upper edges matter: rain of exactly 1.00 in/h and snow of exactly 3.0 in/h are **Severe**; only more
is No Travel. Tests cover the value just below, exactly on and just above every edge. A negative,
infinite or not-a-number value is rejected, never scored.

### Load rules

Applied **in addition** to the wind thresholds. They can raise a wind level, never lower it.

| Wind | Load | Result |
| --- | --- | --- |
| 55 mph or more | any load | No Travel |
| 45 to under 55 mph | **over** 30,000 lb | No Travel |
| 35 to under 45 mph | **over** 40,000 lb | Severe |

* "Over" is strict: a load of exactly 30,000 lb is not over 30,000 lb.
* Load weight is the figure entered, in pounds. It is not assumed to be gross vehicle weight.
* The rules apply to wind only. Rain and snow ignore load.
* Each hazard keeps both levels: `weather_level` (thresholds alone) and `level` (after the load rule),
  plus the rule that raised it, so the effect of load is visible and not folded in silently.
* Load weight must be between 0 and 200,000 lb. The upper bound only catches typos (an extra zero).
  It is required on every request that uses it and is never defaulted, because a default would silently
  change the safety result.

### Risk at a checkpoint

A checkpoint's level is the **highest** of its wind, rain and snow levels. All three hazard levels are
kept, together with the hazard(s) at the top (`governing_hazards`) and a plain-language explanation of
the highest risk, for example: "No Travel risk: wind 47 mph is Severe (45 to 54 mph); with a 32,000 lb
load, wind of 45 to 54 mph is No Travel for a load over 30,000 lb, so it is No Travel."

### Risk miles on a route

Checkpoints are samples and are not always evenly spaced (the last gap is usually shorter), so counting
checkpoints would misstate how much road is affected. Risk is measured in miles:

* Every stretch of road takes the weather of its **nearest checkpoint** along the route. A checkpoint
  stands for the road halfway back to the previous checkpoint and halfway on to the next.
* The first checkpoint also stands for everything back to the origin (the origin has no forecast of its
  own), and the destination checkpoint for everything up to the end. The stretches cover the route
  exactly once, so the miles at each level add up to the route length.
* Example: checkpoints at 25, 50, 75 and 100 miles stand for 0 to 37.5, 37.5 to 62.5, 62.5 to 87.5 and
  87.5 to 100 miles. A checkpoint 1 mile after the previous one stands for about half a mile, not a
  quarter of the route.
* Why nearest rather than "the stretch before each checkpoint": the weather at a checkpoint is a better
  guide to the road on both sides of it than to only the road behind it.
* **Average risk** is the distance-weighted mean of the scores on the 1 to 5 scale above. A route with
  12.5 miles at High (3) and 37.5 at Low (1) averages (12.5 × 3 + 37.5 × 1) / 50 = 1.5. It is rounded to
  3 decimals.
* Total distance is the distance of the last checkpoint (the destination); duration is the route's
  traffic-aware duration from the routing provider.

### Missing weather

A checkpoint without a forecast is **not assessed**. Its stretch is reported as `unknown_miles`. It is
never counted as Low, and it does not enter the average. A route with no forecast anywhere has no
average and no level. Which checkpoints have no forecast, and why, is in Phase 3's rules above.

## 4. Route recommendation (Phase 4)

Rules, in this order:

1. A route with **any** stretch rated No Travel is **unsafe**. It is never recommended, whatever its
   other numbers.
2. A route with no forecast anywhere along it is **not assessed**. It is never recommended, so missing
   data can never make a route look better than a measured one.
3. The remaining routes are ranked by, in this order, where each measure only breaks a tie in the one
   before:
   1. fewest Severe-risk miles
   2. fewest High-risk miles
   3. lowest distance-weighted average risk
   4. shortest travel time
4. A full tie keeps the original order (the route the provider listed first).
5. If every route is unsafe the answer is `no_safe_route`, no route is recommended, and the message says
   so plainly. If nothing can be recommended because forecasts are missing (and not every route is
   unsafe), the answer is `weather_unavailable`.

Measures are compared to 0.001 mile (and average risk to 0.001) and travel time to the second, so
floating point noise cannot decide a tie.

### What the recommendation says

* `message` states the choice, the reason, and which routes were excluded. For every route that is
  **quicker** than the recommended one but ranks lower, it also says why, so "why not the faster
  route?" is answered where the dispatcher reads.
* `deciding_factor` compares the winner with the runner-up and names the first measure that separated
  them. After the first measure the wording is relative ("fewer High-risk miles than Route 3"), because
  the winner is not necessarily the lowest on later measures across every route.
* Each route's `verdict.reason` says why it ranks where it does.
* `caveats` lists every compared route that has stretches with no forecast, with the miles.

### A decision beyond the brief: missing weather and ranking

The brief orders the criteria but does not say what to do when a forecast is missing. Treating unknown
miles as Low would favour routes that were measured less. Treating them as Severe would invent risk.
So unknown miles count as neither: routes are ranked on the miles that **are** known, a route with no
known miles cannot win, and every gap is stated as a caveat. The consequence: a route with a large
unknown share can look better than it is, which is why the caveat is part of the recommendation and the
UI must show it. If a stricter rule is preferred (for example, never recommend a route with gaps over
one without), it is a small change in `route_recommendation_service.py`.

## 5. Forecast slider and heatmap (Phase 6)

### What the slider means

The slider is **relative to the departure the user planned**, from 0 to 48 whole hours. At `h` hours the
analysis is repeated as if the truck left `h` hours later:

* each checkpoint's arrival time is its planned arrival time plus `h` hours
* the weather at each checkpoint is the forecast for that new arrival time (the same hour-matching rules
  as Phase 3, including the 30 minute tolerance and the `beyond_forecast_horizon`,
  `before_forecast_window` and `missing_data` cases)
* each checkpoint's risk, each route's risk miles, average, verdict and the recommendation are worked out
  again with the Phase 4 rules, by the same function the original analysis uses

At 0 hours the screen shows the original analysis itself, not a recomputation, so it always agrees with
what was asked for. A later hour that has no forecast is **unavailable**, not Low and not a copy of the
nearest hour: checkpoints show "No forecast", routes show "Not assessed", the recommendation says no
route can be recommended, and the slider and heatmap legend say how many checkpoints are affected.

### What it does not model

Distances, routes and **travel times are not re-queried**: leaving later does not change the planned
duration, so arrival times move exactly `h` hours. In reality traffic at another hour would change how
long each route takes. This is an approximation, chosen because re-planning every hour would need
49 Google Routes calls, and it is stated in the API response (`travel_times_note`) and on screen under the
slider. For short horizons it is a good approximation; the weather can change much more over a day than
the travel time does.

### How the heatmap is drawn

For the chosen layer (wind, rain or snow) there is one circle per checkpoint of every route, centred on the
checkpoint, coloured by the **risk level of that hazard** at the shown hour, with the colours from the
brief: Low green, Moderate yellow, High orange, Severe red, No Travel dark red. The radius is half the
stretch of road the checkpoint stands for (the `represented_from_miles` to `represented_to_miles` of
Phase 4, with a 2 km minimum), so circles at neighbouring checkpoints just touch. Nothing is interpolated:
there is no value between checkpoints, and the map does not pretend there is one. A checkpoint with no
forecast is drawn as a faint grey circle.

Wind levels include the load rules (a heavy load can raise a level), so the colour is the level that
applies to *this truck*. The legend lists the weather ranges before load rules (taken from the same
threshold tables as the rules, `risk_scales`), and when the load raised some checkpoints, says how many.
Rain and snow have no load rules.

### Live verification

On 2026-12-08 the timeline endpoint was run against the real Open-Meteo service with hand-picked road points
in the US Midwest (not a Google route, since no Google key was available): all 49 steps were returned, values
were real forecasts, an hour beyond the forecast range came back unavailable, and the gzip response was
13 kB for 10 checkpoints. The capture used in the frontend tests is that real response, trimmed to hours 0, 1
and 24 (`frontend/src/test/fixtures/forecast_timeline_live.json`).
