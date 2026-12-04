# Weather-Aware Truck Routing

Helps a truck driver pick the safest of 3 routes. For each route it checks the forecast at every checkpoint
**for the time the truck will actually be there**, rates the risk with the given wind/rain/snow and load rules,
and recommends a route. A heatmap with a 0–48 h slider shows how the weather along the corridor changes after departure.

**Stack:** React 19 + MUI 9 + MapLibre (WebGL) · Django 6 (stateless JSON API) · TomTom · Open-Meteo · OpenFreeMap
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