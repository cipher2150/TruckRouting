import math
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from . import geo, providers, risk

INTERVALS_MI = (10, 25, 50)
HEATMAP_HOURS = 48
MAX_DAYS_AHEAD = 7  # departure + trip + 48 h heatmap must fit in Open-Meteo's ~15-day forecast
MAX_LOAD_LB = 200_000
ROUTE_NAMES = "ABC"
MIN_HEAT_CELLS = 60  # leave room for at least a coarse heatmap


def _error(message, status):
    return JsonResponse({"error": message}, status=status)


def _coord(text):
    lat, lon = (float(x) for x in text.split(","))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):  # also rejects nan
        raise ValueError
    return lat, lon


def _aware_datetime(text):
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError
    return dt


def _parse_plan(q):
    """Validated plan inputs. Raises ValueError with a message for the user."""
    def field(name, parse, message):
        try:
            return parse(q[name])
        except (KeyError, ValueError, TypeError):
            raise ValueError(message) from None

    origin = field("from", _coord, "Pick an origin from the suggestions.")
    destination = field("to", _coord, "Pick a destination from the suggestions.")
    depart = field("depart", _aware_datetime, "Enter a valid departure date and time.")
    load_lb = field("load", float, "Enter the load weight in pounds.")
    interval = field("interval", int, "Choose a checkpoint interval.")
    now = datetime.now(timezone.utc)
    if not 0 <= load_lb <= MAX_LOAD_LB:
        raise ValueError(f"Load weight must be between 0 and {MAX_LOAD_LB:,} lb.")
    if interval not in INTERVALS_MI:
        raise ValueError(f"Checkpoint interval must be one of {INTERVALS_MI} miles.")
    if geo.haversine_mi(origin, destination) < 1:
        raise ValueError("Origin and destination must be at least a mile apart.")
    if depart < now - timedelta(hours=1):
        raise ValueError("Departure time is in the past.")
    if depart > now + timedelta(days=MAX_DAYS_AHEAD):
        raise ValueError(f"Departure must be within the next {MAX_DAYS_AHEAD} days (forecast range).")
    return origin, destination, depart, load_lb, interval


@require_GET
def geocode(request):
    q = request.GET.get("q", "").strip()
    if not 2 <= len(q) <= 120:
        return _error("Type between 2 and 120 characters.", 400)
    try:
        return JsonResponse({"results": providers.search_places(q)})
    except providers.ProviderError as e:
        return _error(str(e), 502)


def _wx_key(lat, lon):
    return round(lat, 2), round(lon, 2)  # ~1 km: routes share roads near both ends, fetch those points once


@require_GET
def plan(request):
    try:
        origin, destination, depart, load_lb, interval = _parse_plan(request.GET)
    except ValueError as e:
        return _error(str(e), 400)

    now = datetime.now(timezone.utc)
    leave_now = depart <= now
    depart_ts = (now if leave_now else depart).timestamp()
    try:
        routes = providers.truck_routes(origin, destination, None if leave_now else depart, load_lb)
        for r in routes:
            r["checkpoints"] = geo.checkpoints(r["points"], r["known_times"], r["length_m"], interval)
        # One weather window serves checkpoints and heatmap: departure hour to max(last arrival, +48 h).
        start = int(depart_ts // 3600 * 3600)
        last_eta = depart_ts + max(c["secs"] for r in routes for c in r["checkpoints"])
        end = max(math.ceil(last_eta / 3600) * 3600, start + HEATMAP_HOURS * 3600)
        cp_keys = sorted({_wx_key(c["lat"], c["lon"]) for r in routes for c in r["checkpoints"]})
        budget = settings.OPEN_METEO_MAX_LOCATIONS
        if len(cp_keys) > budget - MIN_HEAT_CELLS:
            return _error(f"This trip needs {len(cp_keys)} weather checkpoints, more than the weather service allows "
                          "per minute. Choose a wider checkpoint interval.", 400)
        # Every location counts as one Open-Meteo call: coarsen the heatmap until the whole plan fits the budget.
        across = geo.HEATMAP_CELLS_ACROSS
        while True:
            lat_step, lon_step, cells = geo.corridor_cells([r["points"] for r in routes], across)
            if len(cp_keys) + len(cells) <= budget or across <= 4:
                break
            across -= 2
        weather = providers.hourly_weather(cp_keys + cells, start, end)
    except providers.ProviderError as e:
        return _error(str(e), 502)
    cp_weather = dict(zip(cp_keys, weather))

    out = []
    for i, r in enumerate(routes):
        cps = []
        for c in r["checkpoints"]:
            eta = depart_ts + c["secs"]
            h = math.ceil((eta - start) / 3600)  # precipitation at hour T covers the hour ending at T
            w = cp_weather[_wx_key(c["lat"], c["lon"])]
            wind, rain, snow = w["wind"][h], w["rain"][h], w["snow"][h]
            level, cause = risk.assess(wind, rain, snow, load_lb)
            cps.append({
                "mile": c["mile"], "lat": round(c["lat"], 5), "lon": round(c["lon"], 5), "eta": round(eta),
                "wind": wind, "rain": rain, "snow": snow, "level": level, "cause": cause,
            })
        out.append({
            "id": i,
            "name": f"Route {ROUTE_NAMES[i]}",
            "length_mi": round(r["length_m"] / geo.METERS_PER_MILE, 1),
            "duration_s": r["duration_s"],
            "traffic_delay_s": r["traffic_delay_s"],
            "arrival": round(depart_ts + r["duration_s"]),
            "path": [[round(lon, 5), round(lat, 5)] for lat, lon in r["points"]],  # GeoJSON order
            "checkpoints": cps,
            "stats": risk.route_stats(cps),
        })
    ranked, reasons = risk.recommend(out)
    for r, why in zip(ranked, reasons):
        r["reason"] = why

    hours = HEATMAP_HOURS + 1  # hour 0 through hour 48
    heat_cells = [
        {
            "lat": round(lat, 4), "lon": round(lon, 4),
            "wind": w["wind"][:hours], "rain": w["rain"][:hours], "snow": w["snow"][:hours],
            "level": [risk.assess(w["wind"][h], w["rain"][h], w["snow"][h], load_lb)[0] for h in range(hours)],
        }
        for (lat, lon), w in zip(cells, weather[len(cp_keys):])
    ]
    return JsonResponse({
        "departure": round(depart_ts),
        "load_lb": load_lb,
        "recommended": ranked[0]["id"],
        "routes": ranked,
        "heatmap": {"start": start, "lat_step": lat_step, "lon_step": lon_step, "cells": heat_cells},
    })
