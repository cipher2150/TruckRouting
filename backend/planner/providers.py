"""Third-party APIs: TomTom (search + truck routing) and Open-Meteo (hourly forecasts)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import quote

import requests
from django.conf import settings
from django.core.cache import cache

TIMEOUT_S = 25
KG_PER_LB = 0.45359237
WEATHER_CACHE_S = 30 * 60  # forecasts update hourly at most
WEATHER_BATCH = 100  # Open-Meteo answers 414 (URL too long) near 600 points and slows down well before that


class ProviderError(Exception):
    """An upstream API failed. The message is safe to show to users."""


def _get(url, params, service):
    try:
        resp = requests.get(url, params=params, timeout=TIMEOUT_S)
    except requests.RequestException as e:
        # Never echo the exception: its text contains the request URL, which carries the API key.
        raise ProviderError(f"{service} is unreachable, please try again.") from e
    if resp.ok:
        return resp.json()
    if resp.status_code in (401, 403):
        detail = "the API key was rejected"
    elif resp.status_code == 429:
        detail = "rate limit reached, try again in a minute"
    else:
        try:
            body = resp.json()
        except ValueError:
            body = {}
        detail = body.get("reason") or (body.get("detailedError") or {}).get("message") or resp.reason
    raise ProviderError(f"{service}: {detail}")


def _tomtom_key():
    if not settings.TOMTOM_API_KEY:
        raise ProviderError("TOMTOM_API_KEY is not configured on the server.")
    return settings.TOMTOM_API_KEY


def search_places(query):
    data = _get(
        f"{settings.TOMTOM_BASE_URL}/search/2/search/{quote(query, safe='')}.json",
        {"key": _tomtom_key(), "typeahead": "true", "limit": 6},
        "TomTom search",
    )
    return [
        {
            # Country included: "Toronto" alone matches places in Australia, Canada and the US.
            "label": ", ".join(filter(None, [
                r.get("poi", {}).get("name"), r["address"].get("freeformAddress"), r["address"].get("country"),
            ])),
            "lat": r["position"]["lat"],
            "lon": r["position"]["lon"],
        }
        for r in data.get("results", [])
    ]


def truck_routes(origin, destination, depart_at, load_lb):
    """Up to 3 truck routes. depart_at is an aware datetime, or None to leave now."""
    locations = f"{origin[0]},{origin[1]}:{destination[0]},{destination[1]}"
    try:
        data = _get(
            f"{settings.TOMTOM_BASE_URL}/routing/1/calculateRoute/{locations}/json",
            {
                "key": _tomtom_key(),
                "travelMode": "truck",
                "vehicleCommercial": "true",
                # shortcut: cargo weight is a lower bound for gross weight; add a tare-weight input if weight-restricted roads matter.
                "vehicleWeight": round(load_lb * KG_PER_LB),
                "maxAlternatives": 2,
                "departAt": depart_at.isoformat(timespec="seconds") if depart_at else "now",
                "traffic": "true",
                "routeRepresentation": "polyline",
                "extendedRouteRepresentation": "travelTime",
            },
            "TomTom routing",
        )
    except ProviderError as e:
        if "NO_ROUTE_FOUND" in str(e):  # TomTom's docs say to match on the message text
            raise ProviderError(
                "No road route connects these places. Check the country of each pick "
                "(e.g. Toronto, Canada vs Toronto, Australia)."
            ) from e
        raise
    return [
        {
            "points": [(p["latitude"], p["longitude"]) for leg in r["legs"] for p in leg["points"]],
            "known_times": [(p["pointIndex"], p["travelTimeInSeconds"]) for p in r["progress"]],
            "length_m": r["summary"]["lengthInMeters"],
            "duration_s": r["summary"]["travelTimeInSeconds"],
            "traffic_delay_s": r["summary"].get("trafficDelayInSeconds", 0),
        }
        for r in data["routes"]
    ]


def _hour(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:00")


def hourly_weather(locations, start_ts, end_ts):
    """Hourly wind (mph), rain (in/hr) and snow (in/hr) for each (lat, lon), for whole UTC hours start..end.

    Precipitation at hour T is the total over the hour ending at T (Open-Meteo convention).
    """
    def fetch(chunk):
        params = {
            "latitude": ",".join(f"{lat:.4f}" for lat, _ in chunk),
            "longitude": ",".join(f"{lon:.4f}" for _, lon in chunk),
            "hourly": "wind_speed_10m,rain,showers,snowfall",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "timeformat": "unixtime",
            "start_hour": _hour(start_ts),
            "end_hour": _hour(end_ts),
        }
        if settings.OPEN_METEO_API_KEY:
            params["apikey"] = settings.OPEN_METEO_API_KEY
        data = _get(settings.OPEN_METEO_URL, params, "Open-Meteo")
        return data if isinstance(data, list) else [data]  # one location comes back as an object

    # Re-planning the same trip (or changing only the load) reuses forecasts instead of spending rate limit.
    keys = [f"wx:{lat:.4f},{lon:.4f}:{start_ts}:{end_ts}" for lat, lon in locations]
    found = cache.get_many(keys)
    missing = [(loc, key) for loc, key in zip(locations, keys) if key not in found]
    todo = [loc for loc, _ in missing]
    chunks = [todo[i:i + WEATHER_BATCH] for i in range(0, len(todo), WEATHER_BATCH)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = [loc for batch in pool.map(fetch, chunks) for loc in batch]
    # shortcut: a missing hourly value (null) counts as calm/dry; show "no data" instead if gaps ever appear.
    fresh = {
        key: {
            "wind": [w or 0.0 for w in h["wind_speed_10m"]],
            # Rounded to the API's own precision so float noise can't push a value across a threshold.
            "rain": [round((r or 0.0) + (s or 0.0), 3) for r, s in zip(h["rain"], h["showers"])],
            "snow": [s or 0.0 for s in h["snowfall"]],
        }
        for (_, key), h in zip(missing, (loc["hourly"] for loc in results))
    }
    cache.set_many(fresh, WEATHER_CACHE_S)
    found.update(fresh)
    return [found[key] for key in keys]
