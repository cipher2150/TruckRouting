# Weather-Aware Truck Routing

Helps a truck driver pick the safest of 3 routes. For each route it checks the forecast at every checkpoint
**for the time the truck will actually be there**, rates the risk with the given wind/rain/snow and load rules,
and recommends a route. A heatmap with a 0–48 h slider shows how the weather along the corridor changes after departure.

**Stack:** React 19 + MUI 9 + MapLibre (WebGL) · Django 6 (stateless JSON API) · TomTom · Open-Meteo · OpenFreeMap

---

## Quick start (local)

Needs Python 3.11+ and Node 20.19+ (or 22.12+).

```bash
cp .env.example .env              # then paste your TomTom key into TOMTOM_API_KEY (guide below)

# API: http://127.0.0.1:8000
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py runserver

# UI: http://localhost:5173 (second terminal; /api is proxied to Django)
cd frontend
npm install
npm run dev
```

Tests (risk bands, load rules, mile accounting, ranking, checkpoint sampling):

```bash
cd backend && python manage.py test planner
```

## Get your TomTom API key (free, no credit card)

TomTom handles truck routing (with load weight) and the origin/destination search. It is the only key the app needs.

1. Open <https://developer.tomtom.com> and click **Register** (or **Sign up**).
2. Fill in the form and confirm the email TomTom sends you.
3. Log in and open your **Dashboard**, then **Keys**. A default key is created for you; it already covers
   the Routing API and Search API.
4. Copy the key into `.env` as `TOMTOM_API_KEY=...` and restart `runserver`.
5. Check: `curl "http://127.0.0.1:8000/api/geocode?q=Chicago"` should list places.

The free plan allows 2,500 requests a day. One trip plan is 1 routing request; each search pause while typing is 1 search request.
The key stays on the server: the browser only ever calls `/api/*`.

The other services need no setup:
* **Open-Meteo** (weather): no key. The free API is for non-commercial use (10,000 calls/day). For commercial use,
  buy a key and set `OPEN_METEO_URL=https://customer-api.open-meteo.com/v1/forecast` and `OPEN_METEO_API_KEY`.
* **OpenFreeMap** (base map tiles): no key, no limits.

## Deploy (one Docker service)

The `Dockerfile` builds the React app and serves it from Django (WhiteNoise) next to `/api`. One service,
same origin, no CORS. It runs on any Docker host: Render, Railway, Fly.io, Cloud Run.

**Render, step by step**
1. Push this folder to a GitHub repository.
2. On <https://dashboard.render.com>: **New → Web Service**, then connect the repository. Render detects the Dockerfile.
3. Pick the **Free** instance type.
4. Add environment variables:
   * `TOMTOM_API_KEY` = your key
   * `DJANGO_ALLOWED_HOSTS` = `<your-service>.onrender.com`
   * `DJANGO_DEBUG` = `false`
5. **Create Web Service**. When the build finishes, open the `.onrender.com` URL.

To test the image locally: `docker build -t truck-routing . && docker run -p 8000:8000 --env-file .env truck-routing`.

## Configuration

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `TOMTOM_API_KEY` | yes | none | Routing + place search |
| `DJANGO_ALLOWED_HOSTS` | in production | `localhost,127.0.0.1` | Hostnames the server answers |
| `DJANGO_DEBUG` | no | `false` | `true` for local development only |
| `OPEN_METEO_URL` / `OPEN_METEO_API_KEY` | no | public free endpoint | Commercial Open-Meteo |
| `TOMTOM_BASE_URL` | no | `https://api.tomtom.com` | TomTom endpoint |
| `VITE_MAP_STYLE_URL` | no | OpenFreeMap Positron | Base map style (frontend build time) |

## How it works

```
Browser ──/api/geocode──▶ Django ──▶ TomTom Search
Browser ──/api/plan─────▶ Django ──▶ TomTom truck routing (3 routes, per-point travel times)
                                 ──▶ Open-Meteo hourly forecast (checkpoints + heatmap cells, batches of 100 in parallel)
                          ◀── routes, checkpoints, risk, ranking, heatmap (gzipped JSON, ~40 kB)
```

1. **Routes.** TomTom `travelMode=truck` with `vehicleWeight` from the load and traffic for the chosen departure;
   `maxAlternatives=2` gives up to 3 routes. `extendedRouteRepresentation=travelTime` returns the travel time along the line.
2. **Checkpoints.** One every 10 / 25 / 50 miles along each route, plus the destination
   ([`geo.checkpoints`](backend/planner/geo.py)). Each checkpoint's ETA comes from TomTom's own travel times at that
   point (interpolated), not an average speed, so slow city stretches are accounted for.
3. **Weather at ETA.** Hourly wind (mph), rain + showers (in/hr) and snowfall (in/hr) for the hour the truck is there.
   Open-Meteo gives precipitation as the total over the hour *ending* at each timestamp, so the hour ending at or after
   the ETA is the one used.
4. **Risk** ([`risk.assess`](backend/planner/risk.py)). Each condition is rated against the table, the load rules are
   applied to wind, and the worst condition wins. The cause is kept (e.g. "Wind with this load") and shown in the UI.
5. **Route stats.** Each checkpoint covers the road halfway to its neighbours, so the miles per level add up to the
   route length. Average risk = distance-weighted mean level (Low 0 … No Travel 4).
6. **Recommendation** ([`risk.recommend`](backend/planner/risk.py)). Routes are sorted by:
   No Travel miles → Severe miles → High miles → average risk → travel time. Every route card shows the criterion that
   decided its place: why the winner won, and why each other route lost.
7. **Heatmap.** A grid of cells around all routes (one cell of margin on each side, about 100–300 cells). The forecast
   for hours 0–48 after departure, already rated with the same risk rules and load, is fetched **once**.
   Every cell carries all 49 levels, so moving the slider only changes which property the WebGL paint expression
   reads: no network calls and no data upload. 48 slider steps took about 0.2 s in testing.

### Rule decisions (where the spec leaves room)

| Question | Decision |
|---|---|
| A value exactly on a boundary (e.g. rain 0.25) | Goes to the higher level (0.25 in/hr is High). |
| Rain exactly 1.00 / snow exactly 3.0 | Severe: the spec writes No Travel as **>** 1.00 / **>** 3.0. |
| Wind ≥ 55 mph | No Travel for any load. |
| 45–54 mph and load > 30,000 lb | No Travel. |
| 35–44 mph and load > 40,000 lb | Severe. |
| Where do No Travel miles rank? | Before Severe miles. Otherwise a route through No Travel weather could win just because it has fewer *Severe* miles. If every route has No Travel miles, the UI suggests a later departure. |
| Wind measure | Sustained wind at 10 m (not gusts), as the table lists one wind value. |
| Ties in the ranking | Miles are compared to 0.1 mi and average risk to **0.1**, exactly as the UI shows them. Smaller average gaps mostly come from the *same* risky miles spread over a longer route (20 Moderate miles over 1,640 mi averages lower than over 1,331 mi), and they must not outweigh hours of travel time. |
| Heatmap hour 0 | Departure time (rounded down to the hour), so the slider always covers the trip. |

### Validation
The API checks every input before calling any provider: coordinates, origin ≠ destination, departure from 1 h ago up
to 7 days ahead (so the trip and 48 h heatmap fit in the forecast), load 0–200,000 lb, interval 10/25/50.
Provider errors come back as a readable message. The API key is never included in an error.

## Project layout

```
backend/
  config/            settings (all from env), urls, wsgi
  planner/
    risk.py          risk table, load rules, route stats, ranking (pure)
    geo.py           checkpoint sampling, heatmap grid (pure)
    providers.py     TomTom + Open-Meteo HTTP calls
    views.py         /api/geocode, /api/plan: validate → route → weather → rate → rank
    tests.py
frontend/src/
  App.jsx            layout + plan state
  TripForm.jsx       origin/destination, departure, load, interval
  PlaceField.jsx     debounced place search (MUI Autocomplete)
  RouteCards.jsx     ranked route summaries, risk bar, recommendation reason
  RouteMap.jsx       MapLibre map: routes, checkpoints, ETA popups, route labels, heatmap + slider
  lib.js             level names/colours, formatting, fetch helper
Dockerfile           one-service production image
```

## Walkthrough (about 3 minutes)

1. Enter **Chicago, IL → Minneapolis, MN**, departure tomorrow morning, load **42,000 lb**, checkpoints every **10 mi**.
2. **Find safest route.** The map fits to 3 routes. The recommended one is blue and starred. Every card says why it
   won or lost (e.g. "Fewer Severe miles: 0 mi vs 20 mi on Route B" / "Route A has shorter travel time: 18h 20m vs 22h 14m").
3. Each card: travel time, distance, arrival, traffic delay, a bar of miles per risk level, and average risk.
4. Click a checkpoint: mile, ETA, level, wind/rain/snow at that ETA, and what caused the level.
   Click a route line, label or card to switch the highlighted route.
5. Drag the **heatmap slider** from 0 h to 48 h to watch the weather move across the corridor. Hover a cell for its values.
6. Change the load to **25,000 lb** and plan again. Wind in the 35–54 mph range rates lower, because the load rules no longer apply.

## Known limits
* ETAs use TomTom's travel time and don't include driver rest breaks or fuel stops.
* Load weight is passed to TomTom as the vehicle weight. Real gross weight is higher (truck + trailer), so weight-limited roads
  are under-checked; add a tare-weight field if that matters.
* TomTom sometimes finds fewer than 3 distinct routes for short trips; the UI says so.
* Free tiers: TomTom 2,500 requests/day; Open-Meteo 10,000 calls/day (each location counts). A long trip
  at 10-mile spacing uses about 500–700 Open-Meteo calls.
