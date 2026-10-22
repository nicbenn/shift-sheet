"""Shift sheet times and paid hours.

Paid time is the span from each sign on to its sign off, added together.
A break of 30 minutes or more is a meal and is removed when it falls inside
a signed-on duty. A shorter break is a crib and stays paid. A crib that sits
in the gap between duties is still added, because it is paid time even though
it is drawn like a meal bar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MEAL_MINUTES = 30

_DIGITS = re.compile(r"\D+")


class SheetError(ValueError):
    """The sheet data cannot be calculated or drawn."""


def parse_time(value) -> int | None:
    """Return minutes from midnight, or None if the field is blank or unfinished.

    Accepts 0555, 555, and 05:55. Raises SheetError for a finished but
    impossible time such as 2560.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text or text == "----":
        return None
    digits = _DIGITS.sub("", text)
    if not digits:
        if re.search(r"[A-Za-z]", text):
            raise SheetError(f"Time '{text}' needs to be 4 digits, like 0555.")
        return None
    if len(digits) < 3:
        return None
    if len(digits) == 3:
        digits = "0" + digits
    if len(digits) != 4:
        raise SheetError(f"Time '{text}' needs to be 4 digits, like 0555.")
    hours = int(digits[:2])
    minutes = int(digits[2:])
    if hours > 23 or minutes > 59:
        raise SheetError(f"Time '{text}' is not a valid 24-hour time.")
    return hours * 60 + minutes


def format_clock(minutes: int | None) -> str:
    if minutes is None:
        return "----"
    minutes %= 1440
    return f"{minutes // 60:02d}{minutes % 60:02d}"


def format_hours(total: int) -> str:
    """Hours as H.MM, where MM is minutes. 7 hours 58 minutes is 7.58."""
    total = max(int(total), 0)
    hours, minutes = divmod(total, 60)
    return f"{hours}.{minutes:02d}"


def format_words(total: int) -> str:
    total = max(int(total), 0)
    hours, minutes = divmod(total, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours} hour" if hours == 1 else f"{hours} hours")
    if minutes or not parts:
        parts.append(f"{minutes} minute" if minutes == 1 else f"{minutes} minutes")
    return " ".join(parts)


def _interval(start: int, end: int) -> tuple[int, int]:
    if end <= start:
        end += 1440
    return start, end


def _overlap(one: tuple[int, int], other: tuple[int, int]) -> int:
    best = 0
    start_b, end_b = other
    for shift in (-1440, 0, 1440):
        start = max(one[0], start_b + shift)
        end = min(one[1], end_b + shift)
        if end > start:
            best = max(best, end - start)
    return best


def _clean(value, limit: int = 120) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


@dataclass
class DutyResult:
    index: int
    sign_on: str
    sign_off: str
    minutes: int | None
    words: str


@dataclass
class BreakResult:
    start: str
    end: str
    place: str
    minutes: int
    kind: str
    effect: str
    minutes_applied: int
    words: str


@dataclass
class Computation:
    hours_display: str
    hours_words: str
    total_minutes: int | None
    header_sign_on: str
    header_sign_off: str
    meal_lines: list[str]
    duties: list[DutyResult] = field(default_factory=list)
    breaks: list[BreakResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "hoursDisplay": self.hours_display,
            "hoursWords": self.hours_words,
            "totalMinutes": self.total_minutes,
            "headerSignOn": self.header_sign_on,
            "headerSignOff": self.header_sign_off,
            "mealLines": self.meal_lines,
            "duties": [
                {
                    "index": duty.index,
                    "signOn": duty.sign_on,
                    "signOff": duty.sign_off,
                    "minutes": duty.minutes,
                    "words": duty.words,
                }
                for duty in self.duties
            ],
            "breaks": [
                {
                    "start": item.start,
                    "end": item.end,
                    "place": item.place,
                    "minutes": item.minutes,
                    "kind": item.kind,
                    "effect": item.effect,
                    "minutesApplied": item.minutes_applied,
                    "words": item.words,
                }
                for item in self.breaks
            ],
            "warnings": self.warnings,
        }


def _break_dicts(duty: dict) -> list[dict]:
    found: list[dict] = []
    for line in duty.get("lines") or []:
        if isinstance(line, dict) and line.get("type") == "break":
            found.append(line)
    for line in duty.get("breaksAfter") or []:
        if isinstance(line, dict):
            found.append(line)
    return found


def compute(document: dict) -> Computation:
    if not isinstance(document, dict):
        raise SheetError("The sheet data needs to be an object.")

    duties_in = document.get("duties") or []
    if not isinstance(duties_in, list):
        raise SheetError("Duties need to be a list.")

    warnings: list[str] = []
    duty_results: list[DutyResult] = []
    intervals: list[tuple[int, int]] = []
    sign_ons: list[str] = []
    sign_offs: list[str] = []
    worked = 0
    any_complete = False

    for index, duty in enumerate(duties_in, start=1):
        if not isinstance(duty, dict):
            raise SheetError(f"Part {index} is not valid.")
        sign_on = parse_time(duty.get("signOn"))
        sign_off = parse_time(duty.get("signOff"))
        on_text = format_clock(sign_on) if sign_on is not None else ""
        off_text = format_clock(sign_off) if sign_off is not None else ""
        if sign_on is not None:
            sign_ons.append(format_clock(sign_on))
        if sign_off is not None:
            sign_offs.append(format_clock(sign_off))

        minutes = None
        words = "Sign on and sign off are both needed"
        if sign_on is not None and sign_off is not None:
            start, end = _interval(sign_on, sign_off)
            minutes = end - start
            words = format_words(minutes)
            worked += minutes
            any_complete = True
            intervals.append((start, end))
        elif sign_on is not None or sign_off is not None:
            warnings.append(f"Part {index} needs both a sign on and a sign off.")

        duty_results.append(
            DutyResult(index, on_text or "----", off_text or "----", minutes, words)
        )

    for earlier in range(len(intervals)):
        for later in range(earlier + 1, len(intervals)):
            if _overlap(intervals[earlier], intervals[later]):
                warnings.append(
                    f"Part {earlier + 1} and part {later + 1} overlap in time."
                )

    break_results: list[BreakResult] = []
    meal_lines: list[str] = []
    for index, duty in enumerate(duties_in, start=1):
        if not isinstance(duty, dict):
            continue
        for raw in _break_dicts(duty):
            start = parse_time(raw.get("start"))
            end = parse_time(raw.get("end"))
            place = _clean(raw.get("place"), 60)
            if start is None or end is None:
                warnings.append(f"A break on part {index} needs a start and an end.")
                continue
            length = _interval(start, end)[1] - _interval(start, end)[0]
            if length <= 0:
                continue
            kind = "meal" if length >= MEAL_MINUTES else "crib"
            inside = 0
            span = _interval(start, end)
            for duty_span in intervals:
                inside += _overlap(duty_span, span)
            inside = min(inside, length)
            if kind == "meal":
                worked -= inside
                effect = "unpaid"
                applied = inside
                if inside == 0:
                    detail = "already outside signed-on time"
                elif inside < length:
                    detail = f"{format_words(inside)} removed from signed-on time"
                else:
                    detail = "removed from signed-on time"
            else:
                extra = length - inside
                worked += extra
                effect = "paid"
                applied = extra
                if extra:
                    detail = f"{format_words(extra)} added between duties"
                else:
                    detail = "kept inside signed-on time"
            start_text = format_clock(start)
            end_text = format_clock(end)
            break_results.append(
                BreakResult(
                    start_text,
                    end_text,
                    place,
                    length,
                    kind,
                    effect,
                    applied,
                    detail,
                )
            )
            if kind == "meal":
                place_bit = f" {place}" if place else ""
                meal_lines.append(f"MEAL : {start_text} - {end_text}{place_bit}")

    if worked < 0:
        worked = 0

    return Computation(
        hours_display=format_hours(worked) if any_complete else "",
        hours_words=format_words(worked) if any_complete else "",
        total_minutes=worked if any_complete else None,
        header_sign_on=" ".join(sign_ons) if sign_ons else "----",
        header_sign_off=" ".join(sign_offs) if sign_offs else "----",
        meal_lines=meal_lines,
        duties=duty_results,
        breaks=break_results,
        warnings=warnings,
    )


def route_text(line: dict) -> str:
    route = _clean(line.get("route"), 20)
    label = _clean(line.get("codeLabel") or "Dest", 12) or "Dest"
    code = _clean(line.get("code"), 20)
    trip = _clean(line.get("trip"), 8)
    block = _clean(line.get("block"), 12)
    parts = [f"Route: {route}" if route else "Route:"]
    if code:
        parts.append(f"{label}: {code}")
    if trip:
        parts.append(f"Trip: {trip}")
    if block:
        parts.append(f"Block: {block}")
    text = " - ".join(parts)
    if not text.endswith("-"):
        text += " -"
    return text


def break_bar_text(kind: str, start: str, end: str, place: str) -> str:
    label = "Meal" if kind == "meal" else "Crib"
    place_bit = f" at {place}" if place else ""
    return f"{label} from {start} to {end}{place_bit}"
