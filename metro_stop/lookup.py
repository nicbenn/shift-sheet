"""Services, frequency, and first and last departures for one stop."""

from __future__ import annotations

import re
import sqlite3
import statistics
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
BREAK_MINUTES = 90

# Rank, then the word shown on screen. Extended GTFS route types used by Adelaide.
_MODES = {
    "0": (1, "Tram"),
    "1": (2, "Train"),
    "2": (2, "Train"),
    "3": (3, "Bus"),
    "4": (6, "Ferry"),
    "11": (3, "Bus"),
    "701": (5, "Regional"),
    "702": (5, "Regional"),
    "712": (4, "School bus"),
    "714": (4, "School bus"),
}


class LookupError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def normalize_code(value: str) -> str:
    text = (value or "").strip()
    if not re.fullmatch(r"\d{5}", text):
        raise LookupError("Enter the 5-digit stop code.")
    return text


def describe_frequency(times: list[int]) -> str:
    """Typical gap between departures. A long hole in the day is called a break."""
    ordered = sorted(times)
    if len(ordered) < 2:
        return ""
    gaps = [later - earlier for earlier, later in zip(ordered, ordered[1:])]
    running = [gap for gap in gaps if 0 < gap <= BREAK_MINUTES]
    if len(running) * 2 < len(gaps):
        return ""
    low = _percentile(running, 0.25)
    high = _percentile(running, 0.75)
    middle = statistics.median(running)
    lo, hi, typical = _whole(low), _whole(high), _whole(middle)
    if hi - lo <= 4:
        text = "every minute" if typical == 1 else f"every {typical} min"
    else:
        text = f"every {lo}–{hi} min"
    if any(gap > BREAK_MINUTES for gap in gaps):
        text += ", with a break"
    return text


def _percentile(values: list[int], fraction: float) -> float:
    if len(values) == 1:
        return float(values[0])
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _whole(number: float) -> int:
    return int(number + 0.5)


def format_clock(minutes: int) -> dict:
    """Clock time. A GTFS hour of 24 or more is the next morning of the same service day."""
    days, minute = divmod(minutes, 24 * 60)
    text = f"{minute // 60:02d}:{minute % 60:02d}"
    return {"text": text, "nextMorning": days > 0}


def format_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def _parse_date(value: str) -> date | None:
    text = (value or "").strip()
    if len(text) != 8 or not text.isdigit():
        return None
    try:
        return date(int(text[0:4]), int(text[4:6]), int(text[6:8]))
    except ValueError:
        return None


def _natural(text: str) -> tuple:
    return tuple(int(part) if part.isdigit() else part for part in re.split(r"(\d+)", text.lower()))


@dataclass
class _ServiceWindow:
    service_id: str
    days: tuple[bool, ...]
    start: date
    end: date


@dataclass
class _Calendar:
    services: list[_ServiceWindow]
    added: dict[date, set[str]]
    removed: dict[date, set[str]]
    start: date
    end: date

    def active(self, day: date) -> frozenset[str]:
        if day < self.start or day > self.end:
            return frozenset()
        index = day.weekday()
        running = {
            service.service_id
            for service in self.services
            if service.days[index] and service.start <= day <= service.end
        }
        running.update(self.added.get(day, ()))
        running.difference_update(self.removed.get(day, ()))
        return frozenset(running)


@dataclass(frozen=True)
class _Visit:
    service_id: str
    route_id: str
    route: str
    route_name: str
    mode: str
    mode_rank: int
    towards: str
    direction: str
    minute: int


def _mode(route_type: str) -> tuple[int, str]:
    return _MODES.get(route_type, (9, "Service"))


def _load_calendar(connection: sqlite3.Connection) -> _Calendar:
    services = []
    starts: list[date] = []
    ends: list[date] = []
    for row in connection.execute("SELECT * FROM calendar"):
        start = _parse_date(row["start_date"])
        end = _parse_date(row["end_date"])
        if start is None or end is None:
            continue
        services.append(
            _ServiceWindow(
                row["service_id"],
                tuple(bool(row[name]) for name in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")),
                start,
                end,
            )
        )
        starts.append(start)
        ends.append(end)
    added: dict[date, set[str]] = {}
    removed: dict[date, set[str]] = {}
    for row in connection.execute("SELECT service_id, date, exception_type FROM calendar_dates"):
        day = _parse_date(row["date"])
        if day is None:
            continue
        target = added if row["exception_type"] == 1 else removed
        target.setdefault(day, set()).add(row["service_id"])
    meta = {row["key"]: row["value"] for row in connection.execute("SELECT key, value FROM meta")}
    feed_start = _parse_date(meta.get("feed_start", ""))
    feed_end = _parse_date(meta.get("feed_end", ""))
    extra = list(added) + list(removed)
    start = feed_start or (min(starts + extra) if starts or extra else None)
    end = feed_end or (max(ends + extra) if ends or extra else None)
    if start is None or end is None or end < start:
        raise LookupError("This timetable does not say which dates it covers.", 500)
    return _Calendar(services, added, removed, start, end)


def _dates(start: date, end: date):
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def _stop_row(row: sqlite3.Row, parents: dict[str, str]) -> dict:
    parent = parents.get(row["parent_station"] or "", "")
    name = row["stop_name"] or "Unnamed stop"
    if parent and parent != name:
        place = parent
    else:
        place = ""
    return {
        "id": row["stop_id"],
        "code": row["stop_code"],
        "name": name,
        "description": row["stop_desc"] or "",
        "parent": place,
        "lat": row["stop_lat"],
        "lon": row["stop_lon"],
    }


def _matches(connection: sqlite3.Connection, code: str) -> list[dict]:
    rows = list(
        connection.execute(
            """
            SELECT stop_id, stop_code, stop_name, stop_desc, stop_lat, stop_lon, parent_station
            FROM stops
            WHERE stop_code = ?
            ORDER BY stop_name
            """,
            (code,),
        )
    )
    parent_ids = [row["parent_station"] for row in rows if row["parent_station"]]
    parents: dict[str, str] = {}
    if parent_ids:
        marks = ",".join("?" for _ in parent_ids)
        for parent in connection.execute(
            f"SELECT stop_id, stop_name FROM stops WHERE stop_id IN ({marks})",
            parent_ids,
        ):
            parents[parent["stop_id"]] = parent["stop_name"] or ""
    return [_stop_row(row, parents) for row in rows]


def _stop_ids(connection: sqlite3.Connection, stop_id: str) -> list[str]:
    children = [
        row["stop_id"]
        for row in connection.execute("SELECT stop_id FROM stops WHERE parent_station = ?", (stop_id,))
    ]
    return [stop_id, *children]


def _visits(connection: sqlite3.Connection, stop_ids: list[str]) -> list[_Visit]:
    marks = ",".join("?" for _ in stop_ids)
    rows = connection.execute(
        f"""
        SELECT st.depart_min, st.pickup_type, t.service_id, t.headsign, t.direction_id,
               r.route_id, r.short_name, r.long_name, r.route_type
        FROM stop_times st
        JOIN trips t ON t.trip_id = st.trip_id
        JOIN routes r ON r.route_id = t.route_id
        WHERE st.stop_id IN ({marks})
        """,
        stop_ids,
    )
    visits = []
    for row in rows:
        if (row["pickup_type"] or "") == "1":
            continue
        rank, mode = _mode(row["route_type"] or "")
        route = row["short_name"] or row["long_name"] or row["route_id"]
        towards = row["headsign"] or row["long_name"] or route
        visits.append(
            _Visit(
                row["service_id"],
                row["route_id"],
                route,
                row["long_name"] or "",
                mode,
                rank,
                towards,
                row["direction_id"] or "",
                row["depart_min"],
            )
        )
    return visits


def _pattern_for(visits: list[_Visit], active: frozenset[str]) -> tuple:
    buckets: dict[tuple, list] = {}
    for visit in visits:
        if visit.service_id not in active:
            continue
        key = (visit.route_id, visit.towards, visit.direction)
        bucket = buckets.get(key)
        if bucket is None:
            buckets[key] = [visit, [visit.minute]]
        else:
            bucket[1].append(visit.minute)
    groups = []
    for visit, minutes in buckets.values():
        groups.append(
            (
                visit.mode_rank,
                _natural(visit.route),
                visit.towards,
                visit.route_id,
                visit.route,
                visit.route_name,
                visit.mode,
                visit.towards,
                visit.direction,
                tuple(sorted(minutes)),
            )
        )
    groups.sort(key=lambda item: (item[0], item[1], item[2], item[9][0] if item[9] else 0))
    return tuple(groups)


def _services_payload(groups: tuple) -> list[dict]:
    shared = {}
    for group in groups:
        identity = (group[3], group[7])
        shared[identity] = shared.get(identity, 0) + 1
    services = []
    for group in groups:
        minutes = list(group[9])
        towards = group[7]
        if shared[(group[3], towards)] > 1 and group[8]:
            towards = f"{towards} (direction {group[8]})"
        services.append(
            {
                "route": group[4],
                "name": group[5],
                "mode": group[6],
                "towards": towards,
                "first": format_clock(minutes[0]),
                "last": format_clock(minutes[-1]),
                "trips": len(minutes),
                "frequency": describe_frequency(minutes),
            }
        )
    return services


def _weekly(dates: list[date]) -> bool:
    return all((later - earlier).days == 7 for earlier, later in zip(dates, dates[1:]))


def _pattern_title(day_name: str, count: int, total: int) -> str:
    if count == total:
        return f"Every {day_name}"
    if count * 2 >= total:
        return f"Usual {day_name}"
    if count == 1:
        return f"One {day_name}"
    return f"Other {day_name}s"


def _pattern_summary(day_name: str, dates: list[date], total: int) -> str:
    count = len(dates)
    if count == 1:
        return format_date(dates[0])
    span = f"{format_date(dates[0])} – {format_date(dates[-1])}"
    if count == total and _weekly(dates):
        return span
    if _weekly(dates):
        return f"{count} of {total} {day_name}s, {span}"
    return f"{count} of {total} {day_name}s, including {format_date(dates[0])}"


def _other_note(day_name: str, dates: list[date]) -> str:
    if not dates:
        return ""
    dates = sorted(dates)
    noun = day_name if len(dates) == 1 else f"{day_name}s"
    if len(dates) > 8:
        return f"{len(dates)} other {noun} differ from the timetables above."
    listed = ", ".join(format_date(day) for day in dates)
    verb = "differs" if len(dates) == 1 else "differ"
    return f"{len(dates)} other {noun} {verb}: {listed}."


def _select(patterns: list[tuple[tuple, list[date]]], total: int) -> tuple[list, list[date]]:
    ordered = sorted(patterns, key=lambda item: (-len(item[1]), item[1][0]))
    if total <= 8:
        hidden: list[date] = []
        return ordered, hidden
    shown = []
    hidden = []
    for groups, dates in ordered:
        if not shown or (len(dates) >= 2 and len(shown) < 4):
            shown.append((groups, dates))
        else:
            hidden.extend(dates)
    return shown, hidden


def _span(groups: tuple) -> tuple[dict | None, dict | None]:
    minutes = [minute for group in groups for minute in group[9]]
    if not minutes:
        return None, None
    return format_clock(min(minutes)), format_clock(max(minutes))


def _feed_payload(connection: sqlite3.Connection, calendar: _Calendar) -> dict:
    meta = {row["key"]: row["value"] for row in connection.execute("SELECT key, value FROM meta")}
    return {
        "version": meta.get("feed_version") or "",
        "start": format_date(calendar.start),
        "end": format_date(calendar.end),
    }


def lookup(connection: sqlite3.Connection, code: str, stop_id: str | None = None) -> dict:
    """Describe the services at a stop for each day of the week.

    Days that share a timetable are reported together. The usual weekday is the
    timetable that occurs on the most dates. School holidays and other repeated
    patterns are listed separately. One-off dates, such as most public holidays,
    are named rather than given a full timetable of their own.
    """
    normalized = normalize_code(code)
    matches = _matches(connection, normalized)
    if not matches:
        raise LookupError(f"No Adelaide Metro stop uses code {normalized}.", 404)
    calendar = _load_calendar(connection)
    feed = _feed_payload(connection, calendar)
    if stop_id:
        chosen = [match for match in matches if match["id"] == stop_id]
        if not chosen:
            raise LookupError("That stop does not use this code.", 404)
        matches = chosen
    elif len(matches) > 1:
        return {
            "code": normalized,
            "ambiguous": True,
            "matches": matches,
            "stop": None,
            "feed": feed,
            "days": [],
        }

    stop = matches[0]
    visits = _visits(connection, _stop_ids(connection, stop["id"]))
    by_set: dict[frozenset[str], tuple] = {}
    found: dict[tuple, list[date]] = {}
    weekday_dates: list[list[date]] = [[] for _ in range(7)]
    for day in _dates(calendar.start, calendar.end):
        weekday_dates[day.weekday()].append(day)
        active = calendar.active(day)
        groups = by_set.get(active)
        if groups is None:
            groups = _pattern_for(visits, active)
            by_set[active] = groups
        found.setdefault((day.weekday(), groups), []).append(day)

    days = []
    for index, day_name in enumerate(WEEKDAYS):
        if not weekday_dates[index]:
            days.append(
                {
                    "day": day_name,
                    "patterns": [],
                    "note": f"This timetable includes no {day_name}.",
                }
            )
            continue
        grouped: dict[tuple, list[date]] = {}
        for (weekday, groups), dates in found.items():
            if weekday == index:
                grouped[groups] = dates
        patterns = list(grouped.items())
        shown, hidden = _select(patterns, len(weekday_dates[index]))
        payload = []
        for groups, dates in shown:
            first, last = _span(groups)
            payload.append(
                {
                    "title": _pattern_title(day_name, len(dates), len(weekday_dates[index])),
                    "summary": _pattern_summary(day_name, dates, len(weekday_dates[index])),
                    "coversAll": len(dates) == len(weekday_dates[index]),
                    "dates": len(dates),
                    "first": first,
                    "last": last,
                    "services": _services_payload(groups),
                }
            )
        days.append(
            {
                "day": day_name,
                "patterns": payload,
                "note": _other_note(day_name, hidden),
            }
        )
    return {
        "code": normalized,
        "ambiguous": False,
        "matches": matches,
        "stop": stop,
        "feed": feed,
        "days": days,
    }


def format_report(result: dict) -> str:
    if result["ambiguous"]:
        lines = [f"Stop code {result['code']} is used by more than one stop.", ""]
        for match in result["matches"]:
            lines.append(f"  {match['id']}   {match['name']}")
        lines.append("")
        lines.append("Look that stop up again with its stop id.")
        return "\n".join(lines)

    stop = result["stop"]
    feed = result["feed"]
    lines = [f"{stop['code']}   {stop['name']}"]
    if stop.get("parent"):
        lines.append(stop["parent"])
    version = f", version {feed['version']}" if feed.get("version") else ""
    lines.append(f"Timetable {feed['start']} – {feed['end']}{version}")
    next_morning = False
    for day in result["days"]:
        lines.append("")
        lines.append(day["day"])
        for pattern in day["patterns"]:
            if pattern["coversAll"] and len(day["patterns"]) == 1:
                lines.append(f"  {pattern['summary']}")
            else:
                lines.append(f"  {pattern['title']} — {pattern['summary']}")
            services = pattern["services"]
            if not services:
                lines.append("  No services")
                continue
            last = pattern["last"]["text"] + (" next morning" if pattern["last"]["nextMorning"] else "")
            lines.append(f"  First service {pattern['first']['text']} · Last service {last}")
            for service in services:
                end = service["last"]["text"]
                if service["last"]["nextMorning"]:
                    end += "*"
                    next_morning = True
                frequency = service["frequency"] or "-"
                trips = f"{service['trips']} trip" if service["trips"] == 1 else f"{service['trips']} trips"
                lines.append(
                    f"    {service['mode']:<11} {service['route']:<8} to {service['towards']:<32} "
                    f"{service['first']['text']}–{end:<8} {trips:>10}   {frequency}"
                )
        if day["note"]:
            lines.append(f"  {day['note']}")
    if next_morning:
        lines.append("")
        lines.append("* After midnight, still part of that day's service.")
    return "\n".join(lines)
