"""Download the Adelaide Metro GTFS feed and index it in SQLite."""

from __future__ import annotations

import csv
import os
import sqlite3
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

FEED_URL = "https://gtfs.adelaidemetro.com.au/v1/static/latest/google_transit.zip"
USER_AGENT = "AdelaideMetroStopLookup/1.0"

_REQUIRED = ("stops.txt", "routes.txt", "trips.txt", "stop_times.txt")


class FeedError(Exception):
    """The timetable could not be downloaded or read."""


def data_dir() -> Path:
    path = Path(__file__).resolve().parent.parent / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def zip_path() -> Path:
    return data_dir() / "google_transit.zip"


def database_path() -> Path:
    return data_dir() / "metro.sqlite"


def _progress(callback, message: str) -> None:
    if callback:
        callback(message)


def download_feed(dest: Path, progress=None) -> None:
    _progress(progress, "Downloading the Adelaide Metro timetable…")
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(".zip.part")
    request = urllib.request.Request(FEED_URL, headers={"User-Agent": USER_AGENT})
    try:
        response = urllib.request.urlopen(request, timeout=120)
    except urllib.error.URLError as error:
        raise FeedError(f"Could not download the Adelaide Metro timetable. {error.reason}") from error
    try:
        total = int(response.headers.get("Content-Length") or 0)
        got = 0
        with partial.open("wb") as handle:
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                got += len(chunk)
                if total:
                    _progress(progress, f"Downloading the timetable… {got // (1024 * 1024)} of {total // (1024 * 1024)} MB")
    finally:
        response.close()
    os.replace(partial, dest)


def _signature(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_size}:{stat.st_mtime_ns}"


def _lines(archive: zipfile.ZipFile, name: str):
    try:
        handle = archive.open(name)
    except KeyError as error:
        raise FeedError(f"The timetable is missing {name}.") from error

    def rows():
        try:
            for raw in handle:
                yield raw.decode("utf-8-sig").rstrip("\r\n")
        finally:
            handle.close()

    return csv.DictReader(rows())


def _clean(row: dict, key: str) -> str:
    return (row.get(key) or "").strip()


def parse_clock(value: str) -> int | None:
    """Minutes from the start of the GTFS service day. Hours may pass 24."""
    text = (value or "").strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) < 2:
        return None
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
    except ValueError:
        return None
    if minutes < 0 or minutes > 59 or hours < 0:
        return None
    return hours * 60 + minutes


def build_database(source: Path, dest: Path, progress=None) -> None:
    """Index one GTFS zip into a new SQLite file at dest."""
    if not zipfile.is_zipfile(source):
        raise FeedError("The downloaded timetable is not a valid GTFS file.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    connection = sqlite3.connect(dest)
    try:
        connection.execute("PRAGMA journal_mode = OFF")
        connection.execute("PRAGMA synchronous = OFF")
        connection.executescript(
            """
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE stops (
                stop_id TEXT PRIMARY KEY,
                stop_code TEXT,
                stop_name TEXT,
                stop_desc TEXT,
                stop_lat REAL,
                stop_lon REAL,
                location_type TEXT,
                parent_station TEXT
            );
            CREATE TABLE routes (
                route_id TEXT PRIMARY KEY,
                short_name TEXT,
                long_name TEXT,
                route_type TEXT
            );
            CREATE TABLE trips (
                trip_id TEXT PRIMARY KEY,
                route_id TEXT,
                service_id TEXT,
                headsign TEXT,
                direction_id TEXT
            );
            CREATE TABLE stop_times (
                trip_id TEXT,
                stop_id TEXT,
                depart_min INTEGER,
                pickup_type TEXT
            );
            CREATE TABLE calendar (
                service_id TEXT PRIMARY KEY,
                monday INTEGER,
                tuesday INTEGER,
                wednesday INTEGER,
                thursday INTEGER,
                friday INTEGER,
                saturday INTEGER,
                sunday INTEGER,
                start_date TEXT,
                end_date TEXT
            );
            CREATE TABLE calendar_dates (
                service_id TEXT,
                date TEXT,
                exception_type INTEGER
            );
            """
        )
        with zipfile.ZipFile(source) as archive:
            names = set(archive.namelist())
            for name in _REQUIRED:
                if name not in names:
                    raise FeedError(f"The timetable is missing {name}.")
            if "calendar.txt" not in names and "calendar_dates.txt" not in names:
                raise FeedError("The timetable has no calendar.")
            _load_stops(connection, archive, progress)
            _load_routes(connection, archive, progress)
            _load_trips(connection, archive, progress)
            _load_stop_times(connection, archive, progress)
            if "calendar.txt" in names:
                _load_calendar(connection, archive)
            if "calendar_dates.txt" in names:
                _load_calendar_dates(connection, archive)
            version, start, end = _feed_span(archive)
        _progress(progress, "Indexing departure times…")
        connection.executescript(
            """
            CREATE INDEX idx_stops_code ON stops(stop_code);
            CREATE INDEX idx_stops_parent ON stops(parent_station);
            CREATE INDEX idx_stop_times_stop ON stop_times(stop_id);
            """
        )
        connection.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            (
                ("zip_signature", _signature(source)),
                ("feed_version", version),
                ("feed_start", start),
                ("feed_end", end),
            ),
        )
        connection.commit()
    except Exception:
        connection.close()
        if dest.exists():
            dest.unlink()
        raise
    else:
        connection.close()


def _load_stops(connection, archive, progress) -> None:
    _progress(progress, "Reading stops…")
    rows = []
    for row in _lines(archive, "stops.txt"):
        lat = _clean(row, "stop_lat")
        lon = _clean(row, "stop_lon")
        rows.append(
            (
                _clean(row, "stop_id"),
                _clean(row, "stop_code"),
                _clean(row, "stop_name"),
                _clean(row, "stop_desc"),
                float(lat) if lat else None,
                float(lon) if lon else None,
                _clean(row, "location_type"),
                _clean(row, "parent_station"),
            )
        )
    connection.executemany("INSERT INTO stops VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)


def _load_routes(connection, archive, progress) -> None:
    _progress(progress, "Reading routes…")
    rows = [
        (
            _clean(row, "route_id"),
            _clean(row, "route_short_name"),
            _clean(row, "route_long_name"),
            _clean(row, "route_type"),
        )
        for row in _lines(archive, "routes.txt")
    ]
    connection.executemany("INSERT INTO routes VALUES (?, ?, ?, ?)", rows)


def _load_trips(connection, archive, progress) -> None:
    _progress(progress, "Reading trips…")
    rows = [
        (
            _clean(row, "trip_id"),
            _clean(row, "route_id"),
            _clean(row, "service_id"),
            _clean(row, "trip_headsign"),
            _clean(row, "direction_id"),
        )
        for row in _lines(archive, "trips.txt")
    ]
    connection.executemany("INSERT INTO trips VALUES (?, ?, ?, ?, ?)", rows)


def _load_stop_times(connection, archive, progress) -> None:
    _progress(progress, "Reading departure times…")
    batch = []
    seen = 0
    for row in _lines(archive, "stop_times.txt"):
        minute = parse_clock(_clean(row, "departure_time"))
        if minute is None:
            minute = parse_clock(_clean(row, "arrival_time"))
        if minute is None:
            continue
        batch.append(
            (
                _clean(row, "trip_id"),
                _clean(row, "stop_id"),
                minute,
                _clean(row, "pickup_type"),
            )
        )
        seen += 1
        if len(batch) >= 5000:
            connection.executemany("INSERT INTO stop_times VALUES (?, ?, ?, ?)", batch)
            batch.clear()
            if seen % 200000 == 0:
                _progress(progress, f"Reading departure times… {seen:,}")
    if batch:
        connection.executemany("INSERT INTO stop_times VALUES (?, ?, ?, ?)", batch)


def _load_calendar(connection, archive) -> None:
    rows = []
    for row in _lines(archive, "calendar.txt"):
        rows.append(
            (
                _clean(row, "service_id"),
                int(_clean(row, "monday") or "0"),
                int(_clean(row, "tuesday") or "0"),
                int(_clean(row, "wednesday") or "0"),
                int(_clean(row, "thursday") or "0"),
                int(_clean(row, "friday") or "0"),
                int(_clean(row, "saturday") or "0"),
                int(_clean(row, "sunday") or "0"),
                _clean(row, "start_date"),
                _clean(row, "end_date"),
            )
        )
    connection.executemany("INSERT INTO calendar VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def _load_calendar_dates(connection, archive) -> None:
    rows = [
        (_clean(row, "service_id"), _clean(row, "date"), int(_clean(row, "exception_type") or "0"))
        for row in _lines(archive, "calendar_dates.txt")
    ]
    connection.executemany("INSERT INTO calendar_dates VALUES (?, ?, ?)", rows)


def _feed_span(archive: zipfile.ZipFile) -> tuple[str, str, str]:
    version, start, end = "", "", ""
    if "feed_info.txt" in archive.namelist():
        for row in _lines(archive, "feed_info.txt"):
            version = _clean(row, "feed_version")
            start = _clean(row, "feed_start_date")
            end = _clean(row, "feed_end_date")
    return version, start, end


def read_meta(db: Path) -> dict[str, str]:
    connection = sqlite3.connect(db)
    try:
        rows = connection.execute("SELECT key, value FROM meta")
        return {key: value for key, value in rows}
    finally:
        connection.close()


def ensure_database(force: bool = False, progress=None) -> Path:
    """Download the feed when needed and return the path to an up-to-date index."""
    archive = zip_path()
    database = database_path()
    if force or not archive.exists():
        download_feed(archive, progress)
    signature = _signature(archive)
    if database.exists() and not force:
        try:
            if read_meta(database).get("zip_signature") == signature:
                _progress(progress, "Timetable is ready.")
                return database
        except sqlite3.Error:
            pass
    _progress(progress, "Reading the timetable…")
    temporary = database.with_suffix(".sqlite.building")
    build_database(archive, temporary, progress)
    os.replace(temporary, database)
    _progress(progress, "Timetable is ready.")
    return database


def connect(db: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection
