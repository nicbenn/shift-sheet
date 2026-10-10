import csv
import tempfile
import unittest
import zipfile
from pathlib import Path

from metro_stop.feed import build_database, connect
from metro_stop.lookup import LookupError, describe_frequency, lookup
from metro_stop.server import FeedStore, create_app


def _write(folder: Path, name: str, header: list[str], rows: list[tuple]) -> None:
    with (folder / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def fixture_db(root: Path) -> Path:
    folder = root / "gtfs"
    folder.mkdir()
    _write(
        folder,
        "stops.txt",
        ["stop_id", "stop_code", "stop_name", "stop_desc", "stop_lat", "stop_lon", "location_type", "parent_station"],
        [
            ("S1", "11111", "Test Stop", "King William St", "-34.9", "138.6", "0", ""),
            ("D1", "12345", "Dukes North", "", "-35.4", "139.6", "0", ""),
            ("D2", "12345", "Dukes South", "", "-35.5", "139.7", "0", ""),
            ("P1", "22222", "Test Station", "", "-34.9", "138.6", "1", ""),
            ("C1", "33333", "Platform 1", "", "-34.9", "138.6", "0", "P1"),
            ("Q1", "99999", "Quiet Stop", "", "-34.9", "138.6", "0", ""),
        ],
    )
    _write(
        folder,
        "routes.txt",
        ["route_id", "route_short_name", "route_long_name", "route_type"],
        [
            ("500", "500", "Five Hundred", "3"),
            ("501", "501", "School special", "712"),
        ],
    )
    _write(
        folder,
        "calendar.txt",
        ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "start_date", "end_date"],
        [
            ("WD", 1, 1, 1, 1, 1, 0, 0, "20261005", "20261030"),
            ("FRI", 0, 0, 0, 0, 1, 0, 0, "20261005", "20261030"),
            ("SAT", 0, 0, 0, 0, 0, 1, 0, "20261005", "20261031"),
            ("SUN", 0, 0, 0, 0, 0, 0, 1, "20261005", "20261031"),
            ("HOL", 0, 0, 0, 0, 0, 0, 0, "20261005", "20261031"),
        ],
    )
    _write(
        folder,
        "calendar_dates.txt",
        ["service_id", "date", "exception_type"],
        [("WD", "20261026", 2), ("HOL", "20261026", 1)],
    )
    _write(
        folder,
        "feed_info.txt",
        ["feed_publisher_name", "feed_publisher_url", "feed_lang", "feed_start_date", "feed_end_date", "feed_version"],
        [("Test", "https://example.com", "EN", "20261005", "20261031", "test")],
    )

    trips = []
    times = []

    def add(trip_id, route, service, headsign, stop, clock, pickup="0", direction="0"):
        trips.append((route, service, trip_id, headsign, direction))
        times.append((trip_id, clock, clock, stop, "1", pickup))

    for index, clock in enumerate(("06:00:00", "06:20:00", "06:40:00", "07:00:00", "25:10:00")):
        add(f"city{index}", "500", "WD", "City", "S1", clock, direction="0")
    add("drop", "500", "WD", "City", "S1", "12:00:00", pickup="1")
    add("sub0", "500", "WD", "Suburb", "S1", "07:30:00", direction="1")
    add("sub1", "500", "WD", "Suburb", "S1", "17:30:00", direction="1")
    add("school", "501", "FRI", "School", "S1", "15:20:00")
    add("sat", "500", "SAT", "City", "S1", "09:00:00")
    add("hol", "500", "HOL", "City", "S1", "11:00:00")
    add("platform", "500", "SAT", "Platform City", "C1", "08:00:00")

    _write(
        folder,
        "trips.txt",
        ["route_id", "service_id", "trip_id", "trip_headsign", "direction_id"],
        trips,
    )
    _write(
        folder,
        "stop_times.txt",
        ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "pickup_type"],
        times,
    )
    archive = root / "feed.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        for path in folder.iterdir():
            bundle.write(path, path.name)
    database = root / "metro.sqlite"
    build_database(archive, database)
    return database


class FrequencyTests(unittest.TestCase):
    def test_even_gap(self):
        self.assertEqual(describe_frequency([0, 10, 20, 30, 40]), "every 10 min")

    def test_spread_uses_the_middle_half(self):
        self.assertEqual(describe_frequency([0, 10, 20, 50, 80]), "every 10–30 min")

    def test_long_hole_is_a_break(self):
        self.assertEqual(describe_frequency([0, 15, 30, 600]), "every 15 min, with a break")

    def test_one_trip_and_a_long_gap_have_no_interval(self):
        self.assertEqual(describe_frequency([360]), "")
        self.assertEqual(describe_frequency([0, 200]), "")


class LookupTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = fixture_db(Path(self._tmp.name))
        self.conn = connect(self.db)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_usual_monday_and_the_holiday(self):
        result = lookup(self.conn, "11111")
        self.assertEqual(result["stop"]["name"], "Test Stop")
        monday = result["days"][0]
        self.assertEqual(monday["day"], "Monday")
        self.assertEqual(len(monday["patterns"]), 2)

        usual, holiday = monday["patterns"]
        self.assertEqual(usual["title"], "Usual Monday")
        self.assertEqual(usual["first"]["text"], "06:00")
        self.assertEqual(usual["last"]["text"], "01:10")
        self.assertTrue(usual["last"]["nextMorning"])
        city, suburb = usual["services"]
        self.assertEqual(city["towards"], "City")
        self.assertEqual(city["trips"], 5)
        self.assertEqual(city["frequency"], "every 20 min, with a break")
        self.assertEqual(suburb["towards"], "Suburb")
        self.assertEqual(suburb["trips"], 2)
        self.assertEqual(suburb["frequency"], "")

        self.assertEqual(holiday["title"], "One Monday")
        self.assertEqual(holiday["summary"], "26 Oct 2026")
        self.assertEqual(len(holiday["services"]), 1)
        self.assertEqual(holiday["services"][0]["first"]["text"], "11:00")
        self.assertEqual(holiday["services"][0]["trips"], 1)

    def test_friday_includes_the_school_trip_and_sunday_is_empty(self):
        result = lookup(self.conn, "11111")
        friday = next(day for day in result["days"] if day["day"] == "Friday")
        routes = [service["route"] for service in friday["patterns"][0]["services"]]
        self.assertEqual(routes, ["500", "500", "501"])
        school = friday["patterns"][0]["services"][-1]
        self.assertEqual(school["mode"], "School bus")
        self.assertEqual(school["trips"], 1)

        monday_routes = [service["route"] for service in result["days"][0]["patterns"][0]["services"]]
        self.assertNotIn("501", monday_routes)

        sunday = result["days"][6]
        self.assertEqual(sunday["patterns"][0]["services"], [])
        self.assertTrue(sunday["patterns"][0]["coversAll"])

    def test_parent_stop_includes_the_platform(self):
        parent = lookup(self.conn, "22222")
        saturday = next(day for day in parent["days"] if day["day"] == "Saturday")
        self.assertEqual(saturday["patterns"][0]["services"][0]["towards"], "Platform City")

        platform = lookup(self.conn, "33333")
        own = next(day for day in platform["days"] if day["day"] == "Saturday")
        self.assertEqual(own["patterns"][0]["services"][0]["towards"], "Platform City")

    def test_quiet_stop_has_no_services(self):
        result = lookup(self.conn, "99999")
        self.assertTrue(all(pattern["services"] == [] for day in result["days"] for pattern in day["patterns"]))

    def test_shared_code_asks_which_stop(self):
        result = lookup(self.conn, "12345")
        self.assertTrue(result["ambiguous"])
        self.assertEqual(sorted(match["name"] for match in result["matches"]), ["Dukes North", "Dukes South"])
        chosen = lookup(self.conn, "12345", "D1")
        self.assertEqual(chosen["stop"]["name"], "Dukes North")

    def test_rejects_unknown_and_short_codes(self):
        with self.assertRaises(LookupError) as caught:
            lookup(self.conn, "00000")
        self.assertEqual(caught.exception.status, 404)
        with self.assertRaises(LookupError):
            lookup(self.conn, "1234")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = FeedStore()
        self.store.open_ready(fixture_db(Path(self._tmp.name)))
        self.client = create_app(self.store).test_client()

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def test_status_and_stop(self):
        status = self.client.get("/api/status").get_json()
        self.assertTrue(status["ready"])
        self.assertEqual(status["version"], "test")

        response = self.client.get("/api/stops/11111")
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["stop"]["name"], "Test Stop")

        missing = self.client.get("/api/stops/12")
        self.assertEqual(missing.status_code, 400)

        shared = self.client.get("/api/stops/12345")
        self.assertTrue(shared.get_json()["ambiguous"])


if __name__ == "__main__":
    unittest.main()
