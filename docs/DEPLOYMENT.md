# Deployment

The backend runs on **Render** (a web service running Gunicorn) and the frontend on **Vercel** (static files built
from `frontend/`). This document is the full procedure.

> **Status: not deployed.** Nothing in this repository has been deployed to Render or Vercel, so there is no
> hosted address and no hosted acceptance test. What *has* been done: the configuration files were written, the
> backend's production settings were tested in separate Django processes, `render.yaml` was parsed and checked
> against Render's documentation, and the production frontend build was run locally. Gunicorn could not be run on
> the development machine (it does not run on Windows). Treat the steps below as unverified until you have followed
> them once and passed the [post-deploy checklist](#post-deploy-checklist).

## What gets deployed

```
Vercel (static files from frontend/dist)  --https, CORS-->  Render web service (Gunicorn + Django)  -->  routing + weather providers
```

| Part      | Files in this repository         | Runs                                                       |
| --------- | -------------------------------- | ---------------------------------------------------------- |
| Backend   | `render.yaml`, `backend/gunicorn.conf.py`, `backend/requirements.txt` | `gunicorn config.wsgi:application -c gunicorn.conf.py` from `backend/` |
| Frontend  | `frontend/vercel.json`, `frontend/package.json` | `npm ci` then `npm run build`, serving `frontend/dist` |

No database and no migrations: the API is stateless (`DATABASES = {}`), so there is nothing to migrate.

## Before you start

You need:

1. The code on GitHub (see [the repository check](#1-put-the-code-on-github)).
2. A Render account and a Vercel account.
3. A **routing key**, one of: a Google server key (Routes API and Geocoding API enabled), or an OpenRouteService key
   ([api-setup.md](api-setup.md)).
4. A **Google Maps browser key** (Maps JavaScript API enabled) for the map. Without it the site works but the map
   area shows setup help. Address suggestions also need Places API (New) on this key.

The two URLs depend on each other (the frontend needs the backend address; the backend must allow the frontend's
origin), so follow the steps **in this order**.

## 1. Put the code on GitHub

Confirm that the remote is the repository you intend to publish to before pushing:

```powershell
git remote -v
```

Check that no secrets are staged (`git status` must not show any `.env` file; only `.env.example` files are
committed) and push. Both hosts deploy from GitHub.

## 2. Backend on Render

1. In Render choose **New**, then **Blueprint**, connect the GitHub repository, and select the branch. Render reads
   [`render.yaml`](../render.yaml) at the repository root.
2. Render asks for the variables the blueprint marks as secret (it does not store them in the repository). Enter:

   | Variable                   | Value                                                                    |
   | -------------------------- | ------------------------------------------------------------------------ |
   | `ROUTING_PROVIDER`         | `google` or `openrouteservice`                                           |
   | `GOOGLE_ROUTES_API_KEY`    | your Google **server** key (leave empty if using OpenRouteService)       |
   | `OPENROUTESERVICE_API_KEY` | your OpenRouteService key (leave empty if using Google)                  |
   | `CORS_ALLOWED_ORIGINS`     | leave empty for now; you set it in step 4 once the frontend address exists |

   If Render will not accept an empty value for a variable you do not need (the other provider's key, or
   `CORS_ALLOWED_ORIGINS`), delete that variable's entry from `render.yaml` before creating the Blueprint. An unset
   variable behaves the same as an empty one (an unset `CORS_ALLOWED_ORIGINS` falls back to the local development
   origins, which is harmless until you set it in step 4). I did not test Render's prompt.

3. Create the service and wait for the first deploy. The blueprint sets everything else:

   | Variable (set by `render.yaml`) | Value          | Why                                                                |
   | ------------------------------- | -------------- | ------------------------------------------------------------------ |
   | `PYTHON_VERSION`                | `3.13.1`       | Render needs a **full** version here (its documentation: "a fully qualified Python version"); the code was developed on 3.13 |
   | `DJANGO_SECRET_KEY`             | generated      | A fresh random value per environment; never put one in the repository |
   | `DJANGO_DEBUG`                  | `false`        | Never `true` on a hosted service                                    |
   | `DJANGO_TRUST_PROXY_SSL_HEADER` | `true`         | Lets Django see that the request arrived over https, so it can send the HSTS header |
   | `DJANGO_HSTS_SECONDS`           | `3600`         | Browsers insist on https for one hour. Raise only after https is confirmed to work |
   | `LOG_LEVEL`                     | `INFO`         |                                                                    |
   | `UPSTREAM_TIMEOUT_SECONDS`      | `10`           | Per outbound call. A 3-alternative OpenRouteService request alone takes 9 to 10 seconds, and has its own 30 second limit |

   Also configured in the blueprint: `rootDir: backend`, `buildCommand: pip install -r requirements.txt`,
   `startCommand: gunicorn config.wsgi:application -c gunicorn.conf.py`, `healthCheckPath: /api/health/`,
   `plan: free`, `autoDeployTrigger: commit` (a push redeploys).

   `RENDER_EXTERNAL_HOSTNAME` is set by Render itself (the service's `onrender.com` host name) and the backend adds it
   to the allowed hosts automatically. If you attach a custom domain, add it to `DJANGO_ALLOWED_HOSTS`
   (comma-separated).

4. When the deploy is live, copy the service address from the Render dashboard. It looks like
   `https://<service-name>.onrender.com`. **Use the address Render shows you**; do not guess it.
5. Check the health endpoint: open `https://<your-backend>/api/health/`. It should return
   `{"status":"ok","service":"weather-aware-truck-routing-api"}`.

**Gunicorn settings** (`backend/gunicorn.conf.py`): one worker with four threads, a 90 second request timeout,
logs to the console without query strings. One worker is deliberate: the weather forecast cache lives in the
process, so more workers would each call Open-Meteo again for the same places. Change `WEB_CONCURRENCY` only after
moving the cache somewhere shared.

## 3. Frontend on Vercel

1. In Vercel choose **Add New Project**, import the same GitHub repository, and set the **root directory** to
   `frontend`. ([`frontend/vercel.json`](../frontend/vercel.json) sets the Vite framework, `npm ci`,
   `npm run build` and the `dist` output; dashboard labels may be worded differently from this text.)
2. Under **Environment Variables** add (for the Production environment):

   | Variable                   | Value                                                                         |
   | -------------------------- | ----------------------------------------------------------------------------- |
   | `VITE_API_BASE_URL`        | the Render address from step 2.4, starting with `https://`, **no trailing slash** |
   | `VITE_GOOGLE_MAPS_API_KEY` | your Google **browser** key (public by design; restricted in step 5)          |
   | `VITE_GOOGLE_MAPS_MAP_ID`  | optional; leave empty to use Google's demo map ID                              |

   Vite reads these **when the site is built**, so a change needs a redeploy. The build refuses to run on Vercel if
   `VITE_API_BASE_URL` is missing or not an `https://` address, with a message saying so (otherwise the live site
   would quietly call the visitor's own computer).

3. Deploy. Copy the production address, for example `https://<project>.vercel.app` (**use the address Vercel shows
   you**). The static response headers in `vercel.json` add `X-Content-Type-Options`, `X-Frame-Options` and
   `Referrer-Policy`.

## 4. Allow the frontend on the backend (CORS)

In the Render dashboard set `CORS_ALLOWED_ORIGINS` to the **exact origin** of the frontend:

```
https://<project>.vercel.app
```

No trailing slash, no path, and the scheme must be `https://`. Several origins can be listed, separated by commas
(for example a custom domain as well). Saving the variable restarts the service. Without this step the browser
blocks every request from the site with a CORS error.

The API only allows `GET`, `POST` and `OPTIONS`, only the `accept` and `content-type` headers, and only on `/api/*`.
It sends no cookies and uses no login, so no credentials are allowed.

## 5. Restrict the Google keys

An unrestricted key can be copied from the page and used by anyone. Do both:

| Key | Where it lives | Restrict to |
| --- | -------------- | ----------- |
| **Server key** (`GOOGLE_ROUTES_API_KEY`) | Render environment only. Never sent to the browser | **API restriction:** Routes API and Geocoding API only. **Application restriction:** by server IP address if your Render plan gives the service fixed outbound addresses (check Render's documentation; I did not verify this), otherwise rely on the API restriction, a quota, and a budget alert |
| **Browser key** (`VITE_GOOGLE_MAPS_API_KEY`) | Public, inside the built site | **Application restriction:** websites (HTTP referrers) `https://<project>.vercel.app/*` and, if you use one, your custom domain. Add `http://localhost:5173/*` only if you also use the key locally. **API restriction:** Maps JavaScript API (plus Places API (New) if you want address suggestions) |

If the map shows "set up the map" text after deploying, the key is missing, not allowed for the Maps JavaScript API,
or its referrer list does not include the site address you are visiting. Set a daily quota and a budget alert in
Google Cloud for both keys. Vercel **preview** deployments get different addresses and will be blocked by the
referrer list and by CORS; that is expected, and the production domain is the one to use.

## Post-deploy checklist

Run these after the first deploy and after any change to the settings. Replace the placeholders with your own
addresses. A free Render service may take about a minute to answer the first request after being idle.

1. **Health:** `curl https://<your-backend>/api/health/` returns status `ok`.
2. **HTTPS and HSTS:** `curl -I https://<your-backend>/api/health/` should include `strict-transport-security:
   max-age=3600`. Render's documentation says it terminates TLS and redirects http to https, but it does not
   document that it sends `X-Forwarded-Proto`. If the HSTS header is **missing**, Django is not seeing the forwarded
   scheme: the site still works (Render does the redirect), only the HSTS header is absent. Do **not** turn on
   `DJANGO_SSL_REDIRECT` in that case.
3. **CORS:**
   ```
   curl -i -X OPTIONS https://<your-backend>/api/routes/recommend/ \
     -H "Origin: https://<your-frontend>" \
     -H "Access-Control-Request-Method: POST" \
     -H "Access-Control-Request-Headers: content-type"
   ```
   The answer should include `access-control-allow-origin: https://<your-frontend>`. Repeat with a different origin and
   confirm it is **not** echoed.
4. **No secrets in the site:** download the built page's JavaScript and search it. The only key-like value should be the
   browser Maps key. The server keys must not appear anywhere.
5. **A real trip** on the hosted site (see [Acceptance test](#acceptance-test)).
6. **Logs:** in Render's log view, confirm there are no request URLs with query strings, no keys and no addresses.
7. **Mobile:** open the site at a narrow width and check nothing overflows.

### Acceptance test

On the hosted frontend:

1. Plan a real trip of a few hundred miles with a load weight and a departure within the next day. Choose an interval.
2. Confirm: up to three routes that look different on the map (OpenRouteService returns one route on trips over about
   100 km, so use a short trip to see alternatives), real distances and times, a forecast at each checkpoint for its
   arrival hour, risk levels that match the tables in the [README](../README.md#risk-methodology), a recommendation with a
   reason, and all routes on the map.
3. Click a route, a marker and a checkpoint. Move the forecast slider and switch heatmap layers.
4. Open the browser console: no errors. Open the network panel: the analysis and timeline requests go to the backend
   address, and none carries a server key.
5. Write down the date, the trip and what you saw in [ASSESSMENT_READINESS.md](ASSESSMENT_READINESS.md). Do not mark
   it done until you have run it.

## Troubleshooting

| What you see | Likely cause and fix |
| ------------ | -------------------- |
| The page says it cannot reach the API; browser console shows a CORS error | `CORS_ALLOWED_ORIGINS` is missing, has a trailing slash or `http://`, or does not exactly match the address in the address bar. Fix it and let Render restart |
| Requests go to `localhost` | `VITE_API_BASE_URL` was missing when the site was built. Set it on Vercel and **redeploy** |
| Vercel build fails with a message about `VITE_API_BASE_URL` | The variable is missing or not `https://`. Set it and redeploy |
| API answers `400 Bad Request` for every call | The host is not allowed. Render's own host is added automatically; for a custom domain add it to `DJANGO_ALLOWED_HOSTS` |
| `503 service_not_configured` | The key for the selected `ROUTING_PROVIDER` is empty. Set it in Render |
| `Analysis failed` after a long wait | A provider was slow or limited the request. The message names which; try again. A free Render instance that was asleep can also take about a minute |
| Redirect loop after a deploy | `DJANGO_SSL_REDIRECT=true` without the forwarded-scheme header. Remove `DJANGO_SSL_REDIRECT` |
| The map shows setup help | Browser key missing, not authorised for the Maps JavaScript API, or the referrer list does not include this address |
| Startup error mentioning `LOG_LEVEL`, `DJANGO_SECRET_KEY` or `DJANGO_HSTS_SECONDS` | The value is wrong or missing. The message names the variable |

## Security settings and `check --deploy`

With the production settings from `render.yaml`, `python manage.py check --deploy` reports four notes (checked on
2026-12-08). All four are deliberate:

| Note | Meaning | Why it is left |
| ---- | ------- | -------------- |
| `security.W003` | No CSRF middleware | The API has no cookies, sessions or logins, so there is nothing for a forged request to ride on. Revisit if cookie login is ever added |
| `security.W005` | HSTS not applied to subdomains | A commitment for every subdomain; a decision for an owner of a custom domain |
| `security.W021` | HSTS preload not set | The preload list is permanent and needs a domain you own |
| `security.W008` | No https redirect from Django | Render redirects itself, and a Django redirect would loop forever if Render did not send `X-Forwarded-Proto` |

HSTS ramp: start at `3600` (one hour). Once the https site has worked for a while, raise it (for example to a day, then
longer). Browsers remember the value for that long, and a wrong value cannot be undone from the server.

## Limits of the free plans

- Render's documentation says free web services **sleep after 15 minutes without traffic** and that waking takes
  **about one minute**; they get **750 instance hours a month per workspace**, can be **restarted at any time**, run a
  **single instance**, and are described there as not for production use. The in-memory forecast cache is lost on every
  restart or sleep, so the first analysis after a pause calls Open-Meteo again.
- Pre-warm the service before a demo: open `/api/health/` a minute or two earlier.
- Google, OpenRouteService and Open-Meteo have their own quotas and terms (see [api-setup.md](api-setup.md)). Open-Meteo's free
  tier is for non-commercial use and requires the credit that the app shows.

## Rollback

Both dashboards keep earlier deployments, and either can be redeployed from its list. Because the API has no database,
rolling the backend back loses no data. If a bad commit was pushed, reverting it and pushing also redeploys both
(Render's `autoDeployTrigger: commit`; Vercel's Git integration).

## What has and has not been verified

| Item | Status |
| ---- | ------ |
| Backend production settings (hosts, CORS, https flags, HSTS, log level, no database) | **Verified** by tests that start Django in separate processes with each combination |
| `render.yaml` is valid YAML, uses fields in Render's blueprint spec, and the Python version format is valid | **Verified** against Render's documentation (`autoDeploy` was replaced by `autoDeployTrigger`, which the documentation says is the current field) |
| `PORT` default (10000), `RENDER_EXTERNAL_HOSTNAME`, free-plan sleep behaviour | **Verified** against Render's documentation |
| That Render forwards `X-Forwarded-Proto` | **Not verified**: Render's documentation does not say. The setup is safe either way; use checklist item 2 |
| Gunicorn starting with `gunicorn.conf.py` | **Not verified** (cannot run on Windows) |
| The Render blueprint applied; the Vercel project; any hosted address | **Not done** |
| The hosted acceptance test | **Not done** |
| Production frontend build (`npm run build`) | **Verified** locally; no key-shaped string in the bundle |
