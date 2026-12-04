"""Weather risk rules and route ranking. Pure functions, no I/O."""

LEVELS = ("Low", "Moderate", "High", "Severe", "No Travel")
LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)

# Lower edges of Moderate, High, Severe and No Travel, straight from the spec table.
WIND_MPH = (25, 35, 45, 55)
RAIN_IN_HR = (0.10, 0.25, 0.50, 1.00)
SNOW_IN_HR = (0.5, 1.0, 2.0, 3.0)


def _band(value, edges, strict_top=False):
    """Level for a value; a value on an edge belongs to the higher level.
    strict_top: the spec writes No Travel as '>' for rain/snow, so the top edge itself stays Severe."""
    *lower, top = edges
    if value > top or (value == top and not strict_top):
        return NO_TRAVEL
    return sum(value >= edge for edge in lower)


def assess(wind_mph, rain_in_hr, snow_in_hr, load_lb):
    """Risk level of one checkpoint and the condition that drives it ('wind', 'wind+load', 'rain', 'snow' or None)."""
    wind = _band(wind_mph, WIND_MPH)  # >=55 mph is already No Travel for any load
    wind_cause = "wind"
    if wind == SEVERE and load_lb > 30_000:  # 45-54 mph
        wind, wind_cause = NO_TRAVEL, "wind+load"
    elif wind == HIGH and load_lb > 40_000:  # 35-44 mph
        wind, wind_cause = SEVERE, "wind+load"
    candidates = [
        (wind, wind_cause),
        (_band(rain_in_hr, RAIN_IN_HR, strict_top=True), "rain"),
        (_band(snow_in_hr, SNOW_IN_HR, strict_top=True), "snow"),
    ]
    level, cause = max(candidates, key=lambda c: c[0])  # first max wins on ties
    return level, (cause if level > LOW else None)


def route_stats(checkpoints):
    """Miles per level and distance-weighted average level.
    Each checkpoint covers the road halfway to its neighbours, so the miles add up to the route length."""
    miles = [0.0] * len(LEVELS)
    last = len(checkpoints) - 1
    for i, cp in enumerate(checkpoints):
        start = (checkpoints[i - 1]["mile"] + cp["mile"]) / 2 if i > 0 else cp["mile"]
        end = (cp["mile"] + checkpoints[i + 1]["mile"]) / 2 if i < last else cp["mile"]
        miles[cp["level"]] += end - start
    total = sum(miles)
    avg = sum(level * m for level, m in enumerate(miles)) / total if total else 0.0
    # Rounded here so ranking compares exactly what the UI shows.
    return {
        "miles": [round(m, 1) for m in miles],
        "avg_risk": round(avg, 2),
        "max_level": max(cp["level"] for cp in checkpoints),
    }


def rank_key(route):
    """Spec order: fewest Severe miles, fewest High miles, lowest average risk, shortest time.
    No Travel miles come first, otherwise a route with No Travel stretches could beat one with Severe miles."""
    s = route["stats"]
    return (s["miles"][NO_TRAVEL], s["miles"][SEVERE], s["miles"][HIGH], s["avg_risk"], route["duration_s"])


def _miles(v):
    return f"{v:g} mi"


def _duration(seconds):
    return f"{int(seconds // 3600)}h {int(seconds % 3600 // 60):02d}m"


# One entry per rank_key element: how to describe it when it decides the recommendation.
CRITERIA = (
    ("Fewest No Travel miles", _miles),
    ("Fewest Severe miles", _miles),
    ("Fewest High miles", _miles),
    ("Lowest average risk", "{:g}".format),
    ("Shortest travel time", _duration),
)


def recommend(routes):
    """Sorts routes best-first and returns a one-line reason the winner beat the runner-up."""
    ranked = sorted(routes, key=rank_key)
    if len(ranked) < 2:
        return ranked, "Only one route is available."
    best, runner_up = ranked[0], ranked[1]
    for (label, fmt), a, b in zip(CRITERIA, rank_key(best), rank_key(runner_up)):
        if a != b:
            return ranked, f"{label}: {fmt(a)} vs {fmt(b)} on {runner_up['name']}."
    return ranked, f"Tied with {runner_up['name']} on every criterion."
