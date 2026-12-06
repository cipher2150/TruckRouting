from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase

from . import geo, providers, risk
from .risk import HIGH, LOW, MODERATE, NO_TRAVEL, SEVERE


class RiskRulesTest(SimpleTestCase):
    def level(self, wind=0, rain=0, snow=0, load=0):
        return risk.assess(wind, rain, snow, load)[0]

    def test_wind_bands_edges_go_up(self):
        for mph, want in [(24.9, LOW), (25, MODERATE), (34.9, MODERATE), (35, HIGH), (44.9, HIGH),
                          (45, SEVERE), (54.9, SEVERE), (55, NO_TRAVEL)]:
            self.assertEqual(self.level(wind=mph), want, mph)

    def test_rain_bands_top_is_strict(self):
        for inch, want in [(0.09, LOW), (0.10, MODERATE), (0.25, HIGH), (0.50, SEVERE), (1.00, SEVERE),
                           (1.01, NO_TRAVEL)]:
            self.assertEqual(self.level(rain=inch), want, inch)

    def test_snow_bands_top_is_strict(self):
        for inch, want in [(0.4, LOW), (0.5, MODERATE), (1.0, HIGH), (2.0, SEVERE), (3.0, SEVERE),
                           (3.1, NO_TRAVEL)]:
            self.assertEqual(self.level(snow=inch), want, inch)

    def test_load_rules(self):
        self.assertEqual(risk.assess(60, 0, 0, 0), (NO_TRAVEL, "wind"))
        self.assertEqual(risk.assess(50, 0, 0, 30_000), (SEVERE, "wind"))
        self.assertEqual(risk.assess(50, 0, 0, 30_001), (NO_TRAVEL, "wind+load"))
        self.assertEqual(risk.assess(40, 0, 0, 40_000), (HIGH, "wind"))
        self.assertEqual(risk.assess(40, 0, 0, 40_001), (SEVERE, "wind+load"))
        self.assertEqual(risk.assess(30, 0, 0, 80_000), (MODERATE, "wind"))

    def test_worst_condition_wins(self):
        self.assertEqual(risk.assess(26, 0, 1.2, 0), (HIGH, "snow"))
        self.assertEqual(risk.assess(5, 0, 0, 0), (LOW, None))


def route(name, levels_by_mile, duration_s=3600):
    cps = [{"mile": m, "level": lvl} for m, lvl in levels_by_mile]
    return {"name": name, "duration_s": duration_s, "stats": risk.route_stats(cps)}


class RouteRankingTest(SimpleTestCase):
    def test_each_checkpoint_covers_half_way_to_neighbours(self):
        stats = route("A", [(0, LOW), (10, SEVERE), (20, LOW), (25, HIGH)])["stats"]
        self.assertEqual(stats["miles"], [12.5, 0, 2.5, 10.0, 0])
        self.assertEqual(stats["avg_risk"], 1.4)
        self.assertEqual(stats["max_level"], SEVERE)

    def test_no_travel_ranks_below_severe(self):
        severe = route("Severe", [(0, SEVERE), (10, LOW)])
        blocked = route("Blocked", [(0, NO_TRAVEL), (10, LOW)])
        ranked, reasons = risk.recommend([blocked, severe])
        self.assertEqual(ranked[0]["name"], "Severe")
        self.assertEqual(reasons, ["Fewer No Travel miles: 0 mi vs 5 mi on Blocked.",
                                   "Severe has fewer No Travel miles: 0 mi vs 5 mi."])

    def test_order_severe_then_high_then_avg_then_time(self):
        a = route("A", [(0, SEVERE), (10, LOW)], duration_s=100)
        b = route("B", [(0, HIGH), (10, HIGH)], duration_s=200)
        self.assertEqual(risk.recommend([a, b])[0][0]["name"], "B")
        c = route("C", [(0, MODERATE), (10, LOW)], duration_s=900)
        d = route("D", [(0, LOW), (10, LOW)], duration_s=9000)
        self.assertEqual(risk.recommend([c, d])[0][0]["name"], "D")
        e = route("E", [(0, LOW), (10, LOW)], duration_s=5400)
        ranked, reasons = risk.recommend([d, e])
        self.assertEqual(ranked[0]["name"], "E")
        self.assertEqual(reasons[0], "Shorter travel time: 1h 30m vs 2h 30m on D.")

    def test_same_risky_miles_on_a_longer_route_do_not_beat_a_faster_route(self):
        # Real case: 20 Moderate miles on each route; the longer ones only had a lower average because of dilution.
        short = route("A", [(0, MODERATE), (40, LOW), (1331, LOW)], duration_s=66_000)
        long = route("C", [(0, MODERATE), (40, LOW), (1640, LOW)], duration_s=80_040)
        ranked, reasons = risk.recommend([long, short])
        self.assertEqual(ranked[0]["name"], "A")
        self.assertEqual(reasons, ["Shorter travel time: 18h 20m vs 22h 14m on C.",
                                   "A has shorter travel time: 18h 20m vs 22h 14m."])


class GeoTest(SimpleTestCase):
    def test_checkpoints_every_interval_plus_destination(self):
        points = [(0.0, 0.0), (1.0, 0.0)]  # ~69.1 mi due north
        length_m = geo.haversine_mi(*points) * geo.METERS_PER_MILE
        cps = geo.checkpoints(points, [(0, 0), (1, 3600)], length_m, 25)
        self.assertEqual([c["mile"] for c in cps], [0, 25, 50, 69.1])
        self.assertAlmostEqual(cps[1]["lat"], 25 / 69.09, places=3)
        self.assertAlmostEqual(cps[1]["secs"], 3600 * 25 / 69.09, delta=1)
        self.assertEqual(cps[-1]["secs"], 3600)

    def test_fewer_cells_across_means_fewer_cells(self):
        path = [[(40.0 + t / 1000, -110.0 + t / 50) for t in range(1001)]]  # dense like a real route
        self.assertLess(len(geo.corridor_cells(path, 12)[2]), len(geo.corridor_cells(path)[2]))

    def test_corridor_covers_route_with_one_cell_margin(self):
        lat_step, lon_step, cells = geo.corridor_cells([[(40.0, -100.0), (41.0, -99.0)]])
        self.assertGreaterEqual(lat_step, geo.MIN_CELL_DEG)
        for lat, lon in [(40.0, -100.0), (41.0, -99.0)]:
            near = [c for c in cells if abs(c[0] - lat) <= lat_step and abs(c[1] - lon) <= lon_step]
            self.assertGreaterEqual(len(near), 4)


class WeatherCacheTest(SimpleTestCase):
    def test_second_request_for_same_points_is_served_from_cache(self):
        cache.clear()
        hourly = {"wind_speed_10m": [10.0], "rain": [0.1], "showers": [None], "snowfall": [0.0]}
        with mock.patch.object(providers, "_get", side_effect=lambda url, params, name: [
            {"hourly": hourly} for _ in params["latitude"].split(",")
        ]) as get:
            first = providers.hourly_weather([(1.0, 2.0), (3.0, 4.0)], 0, 3600)
            second = providers.hourly_weather([(3.0, 4.0), (5.0, 6.0)], 0, 3600)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.args[1]["latitude"], "5.0000")  # only the new point was fetched
        self.assertEqual(first[1], second[0])
        self.assertEqual(second[1]["rain"], [0.1])
