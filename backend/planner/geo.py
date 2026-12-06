"""Geometry helpers: checkpoints along a route and the heatmap grid around it. Pure functions, no I/O."""
from bisect import bisect_left
from math import asin, cos, floor, radians, sin, sqrt

EARTH_RADIUS_MI = 3958.8
METERS_PER_MILE = 1609.344
HEATMAP_CELLS_ACROSS = 28  # default grid density: roughly 100-350 cells for a corridor
MIN_CELL_DEG = 0.1  # ~7 mi, about the resolution of the forecast models themselves


def haversine_mi(a, b):
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MI * asin(sqrt(h))


def _interp(x, xs, ys):
    """Linear interpolation of ys at x; xs ascending (repeats allowed), clamped at both ends."""
    i = min(max(bisect_left(xs, x), 1), len(xs) - 1)
    x0, x1 = xs[i - 1], xs[i]
    t = (x - x0) / (x1 - x0) if x1 > x0 else 0.0
    t = min(max(t, 0.0), 1.0)
    return ys[i - 1] + t * (ys[i] - ys[i - 1])


def checkpoints(points, known_times, length_m, interval_mi):
    """Checkpoints every interval_mi from origin, plus the destination.

    points: [(lat, lon)] route polyline.
    known_times: [(point_index, seconds_from_departure)] from the router; always has the first and last point.
    Returns [{mile, lat, lon, secs}] where secs is the travel time to reach the checkpoint.
    """
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + haversine_mi(a, b))
    # Scale so mile markers end exactly at the router's reported length.
    scale = (length_m / METERS_PER_MILE) / cum[-1] if cum[-1] else 1.0
    cum = [c * scale for c in cum]
    total = cum[-1]

    known = sorted(known_times)
    known_miles = [cum[i] for i, _ in known]
    known_secs = [s for _, s in known]

    marks = [k * interval_mi for k in range(int(total // interval_mi) + 1)]
    if total - marks[-1] > 0.05:
        marks.append(total)
    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    return [
        {
            "mile": round(m, 1),
            "lat": _interp(m, cum, lats),
            "lon": _interp(m, cum, lons),
            "secs": _interp(m, known_miles, known_secs),
        }
        for m in marks
    ]


def corridor_cells(paths, cells_across=HEATMAP_CELLS_ACROSS):
    """Grid cells covering every route plus one cell on each side; fewer cells_across = bigger cells.

    paths: list of [(lat, lon)]. Returns (lat_step, lon_step, [(lat, lon) cell centres]).
    Cells are square on the map: lon_step is widened by 1/cos(latitude).
    """
    pts = [p for path in paths for p in path]
    lats = [p[0] for p in pts]
    lons = [p[1] for p in pts]
    k = cos(radians((min(lats) + max(lats)) / 2))
    span = max(max(lats) - min(lats), (max(lons) - min(lons)) * k)
    lat_step = max(span / cells_across, MIN_CELL_DEG)
    lon_step = lat_step / k
    cells = set()
    for lat, lon in pts:
        i, j = floor(lat / lat_step), floor(lon / lon_step)
        cells.update((i + di, j + dj) for di in (-1, 0, 1) for dj in (-1, 0, 1))
    centres = [((i + 0.5) * lat_step, (j + 0.5) * lon_step) for i, j in sorted(cells)]
    return lat_step, lon_step, centres
