"""Draw a one-page shift sheet in the depot template layout."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from shift_sheet.model import (
    MEAL_MINUTES,
    SheetError,
    break_bar_text,
    compute,
    format_clock,
    parse_time,
    route_text,
)

CLOSING_NOTE = (
    "Please Close all Doors, Windows & Hatches, and Report any Defects"
)

_FONTS: dict[str, str] | None = None


def font_names() -> dict[str, str]:
    global _FONTS
    if _FONTS is not None:
        return _FONTS
    regular = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf")
    bold = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arialbd.ttf")
    italic = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "ariali.ttf")
    bold_italic = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arialbi.ttf")
    if all(os.path.exists(path) for path in (regular, bold, italic, bold_italic)):
        pdfmetrics.registerFont(TTFont("SheetSans", regular))
        pdfmetrics.registerFont(TTFont("SheetSans-Bold", bold))
        pdfmetrics.registerFont(TTFont("SheetSans-Italic", italic))
        pdfmetrics.registerFont(TTFont("SheetSans-BoldItalic", bold_italic))
        _FONTS = {
            "regular": "SheetSans",
            "bold": "SheetSans-Bold",
            "italic": "SheetSans-Italic",
            "bolditalic": "SheetSans-BoldItalic",
        }
    else:
        _FONTS = {
            "regular": "Helvetica",
            "bold": "Helvetica-Bold",
            "italic": "Helvetica-Oblique",
            "bolditalic": "Helvetica-BoldOblique",
        }
    return _FONTS


@dataclass
class FlowLine:
    kind: str
    text: str = ""
    time: str = ""
    face: str = "regular"
    size: float = 8.5
    underline: bool = False
    bar: bool = False
    column_break: bool = False
    lines: list[str] = field(default_factory=list)
    height: float = 12


def _wrap(text: str, font: str, size: float, width: float) -> list[str]:
    words = (text or "").split()
    if not words:
        return [""]
    rows: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = f"{current} {word}"
        if pdfmetrics.stringWidth(trial, font, size) <= width:
            current = trial
        else:
            rows.append(current)
            current = word
    rows.append(current)
    return rows


def _note_face(style: str, fonts: dict[str, str]) -> str:
    if style == "warning":
        return fonts["bold"]
    if style == "plain":
        return fonts["regular"]
    return fonts["italic"]


def _prepare_break(raw: dict) -> FlowLine | None:
    start = parse_time(raw.get("start"))
    end = parse_time(raw.get("end"))
    if start is None or end is None:
        return None
    length = end - start if end > start else end + 1440 - start
    if length <= 0:
        return None
    kind = "meal" if length >= MEAL_MINUTES else "crib"
    place = " ".join(str(raw.get("place") or "").split())
    return FlowLine(
        kind="bar",
        bar=True,
        text=break_bar_text(kind, format_clock(start), format_clock(end), place),
        size=8,
        height=16,
    )


def flow_lines(document: dict, column_width: float, scale: float) -> list[FlowLine]:
    fonts = font_names()
    duties = document.get("duties") or []
    show_closing = bool(document.get("showClosingNote", True))
    prepared: list[FlowLine] = []

    def add_text(kind: str, text: str, face: str, size: float, underline: bool = False, time: str = ""):
        size *= scale
        wrapped = _wrap(text, face, size, column_width) if not time else [text]
        leading = size + 2.4
        prepared.append(
            FlowLine(
                kind=kind,
                text=text,
                time=time,
                face=face,
                size=size,
                underline=underline,
                lines=wrapped,
                height=max(leading, len(wrapped) * leading) + (1.6 if underline else 0),
            )
        )

    for index, duty in enumerate(duties):
        if not isinstance(duty, dict):
            continue
        sign_on = parse_time(duty.get("signOn"))
        sign_off = parse_time(duty.get("signOff"))
        add_text(
            "sign",
            "Sign On",
            fonts["bold"],
            9,
            time=format_clock(sign_on) if sign_on is not None else "----",
        )
        prepared[-1].height += 8

        for raw in duty.get("lines") or []:
            if not isinstance(raw, dict):
                continue
            kind = raw.get("type")
            if kind == "blank":
                prepared.append(FlowLine(kind="blank", height=8 * scale))
            elif kind == "column":
                prepared.append(FlowLine(kind="column", column_break=True, height=0))
            elif kind == "break":
                bar = _prepare_break(raw)
                if bar:
                    bar.size *= scale
                    bar.height *= scale
                    prepared.append(bar)
            elif kind == "route":
                add_text("route", route_text(raw), fonts["italic"], 8.2, underline=True)
            elif kind == "point":
                name = " ".join(str(raw.get("name") or "").split())
                when = parse_time(raw.get("time"))
                add_text(
                    "point",
                    name or " ",
                    fonts["regular"],
                    8.2,
                    underline=bool(raw.get("underline")),
                    time=format_clock(when) if when is not None else "",
                )
            elif kind == "arrive":
                place = " ".join(str(raw.get("place") or "").split())
                when = parse_time(raw.get("time"))
                if when is not None and place:
                    text = f"Arrive {place} at {format_clock(when)}"
                elif place:
                    text = f"Arrive {place}"
                else:
                    text = ""
                if text:
                    add_text("arrive", text, fonts["italic"], 8.2)
            elif kind == "note":
                text = " ".join(str(raw.get("text") or "").split())
                if text:
                    add_text("note", text, _note_face(str(raw.get("style") or "instruction"), fonts), 8.2)
            else:
                continue

        show_finish = sign_off is not None or index < len(duties) - 1
        if index == len(duties) - 1 and show_closing:
            add_text("closing", CLOSING_NOTE, fonts["bold"], 7.6)
            prepared[-1].height += 1

        if show_finish:
            add_text(
                "finish",
                "Depot Finish",
                fonts["bold"],
                9,
                time=format_clock(sign_off) if sign_off is not None else "----",
            )
            prepared[-1].height += 4

        for raw in duty.get("breaksAfter") or []:
            if isinstance(raw, dict):
                bar = _prepare_break(raw)
                if bar:
                    bar.size *= scale
                    bar.height *= scale
                    prepared.append(bar)
                    prepared[-1].height += 3

    return prepared


def split_columns(lines: list[FlowLine], height: float) -> tuple[list[FlowLine], list[FlowLine], bool]:
    left: list[FlowLine] = []
    right: list[FlowLine] = []
    used = 0.0
    on_left = True
    for line in lines:
        if line.column_break and on_left:
            on_left = False
            used = 0.0
            continue
        if on_left and left and used + line.height > height:
            on_left = False
            used = 0.0
        if on_left:
            left.append(line)
        else:
            right.append(line)
        used += line.height
    overflow = (not on_left) and used > height + 0.5
    return left, right, overflow


def _draw_ends(c: canvas.Canvas, label: str, time_text: str, x: float, baseline: float, width: float, font: str, size: float):
    """Sign on and depot finish: label on the left, time on the right, no dots."""
    c.setFillColorRGB(0, 0, 0)
    c.setFont(font, size)
    c.drawString(x, baseline, label)
    if time_text:
        c.drawRightString(x + width, baseline, time_text)


def _draw_leader(c: canvas.Canvas, text: str, time_text: str, x: float, baseline: float, width: float, font: str, size: float):
    time_width = pdfmetrics.stringWidth(time_text, font, size) if time_text else 0
    max_text = width - time_width - (10 if time_text else 0)
    shown = text
    if pdfmetrics.stringWidth(shown, font, size) > max_text and max_text > 12:
        while shown and pdfmetrics.stringWidth(shown + "...", font, size) > max_text:
            shown = shown[:-1]
        shown = shown.rstrip() + "..."
    c.setFont(font, size)
    c.drawString(x, baseline, shown)
    if not time_text:
        return
    c.drawRightString(x + width, baseline, time_text)
    left = x + pdfmetrics.stringWidth(shown, font, size) + 2
    right = x + width - time_width - 2
    dot_width = pdfmetrics.stringWidth(".", font, size) or 1
    dots = []
    cursor = left
    while cursor + dot_width <= right:
        dots.append(".")
        cursor += dot_width
    if dots:
        c.drawString(left, baseline, "".join(dots))


def _draw_flow(c: canvas.Canvas, lines: list[FlowLine], x: float, top: float, width: float):
    fonts = font_names()
    y = top
    for line in lines:
        if line.bar:
            pad = 1.5
            bar_height = max(11 * (line.size / 8), line.height - 4)
            bottom = y - line.height + 2
            c.setFillColorRGB(0, 0, 0)
            c.rect(x, bottom, width, bar_height, fill=1, stroke=0)
            c.setFillColorRGB(1, 1, 1)
            c.setFont(fonts["bold"], line.size)
            c.drawCentredString(x + width / 2, bottom + 3.1, line.text)
            c.setFillColorRGB(0, 0, 0)
            y -= line.height
            continue
        if line.kind == "blank":
            y -= line.height
            continue

        cursor = y - line.size - 0.4
        rows = line.lines or [line.text]
        if line.kind in {"sign", "finish"}:
            _draw_ends(c, rows[0], line.time, x, cursor, width, line.face, line.size)
        elif line.time:
            _draw_leader(c, rows[0], line.time, x, cursor, width, line.face, line.size)
            if line.underline:
                c.setStrokeColorRGB(0, 0, 0)
                c.setLineWidth(0.6)
                c.line(x, cursor - 1.6, x + width, cursor - 1.6)
        else:
            for row in rows:
                c.setFillColorRGB(0, 0, 0)
                c.setFont(line.face, line.size)
                c.drawString(x, cursor, row)
                if line.underline:
                    text_width = pdfmetrics.stringWidth(row, line.face, line.size)
                    c.setStrokeColorRGB(0, 0, 0)
                    c.setLineWidth(0.7)
                    c.line(x, cursor - 1.5, x + text_width, cursor - 1.5)
                cursor -= line.size + 2.4
        y -= line.height
    return y


def _cell_text(c, text, font, size, x, y, align="left"):
    c.setFillColorRGB(0, 0, 0)
    c.setFont(font, size)
    if align == "right":
        c.drawRightString(x, y, text)
    elif align == "center":
        c.drawCentredString(x, y, text)
    else:
        c.drawString(x, y, text)


def render_pdf(document: dict) -> tuple[bytes, str | None]:
    if not isinstance(document, dict):
        raise SheetError("The sheet data needs to be an object.")
    result = compute(document)
    fonts = font_names()

    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    number = " ".join(str(document.get("shiftNumber") or "").split()) or "----"
    c.setTitle(f"SHIFT {number}")
    c.setAuthor("Shift Sheet Generator")

    page_width, page_height = A4
    left = 11 * mm
    right = page_width - 11 * mm
    top = page_height - 10 * mm
    bottom = 10 * mm
    width = right - left
    rule = 1.15

    depot = " ".join(str(document.get("depot") or "").split())
    day_type = " ".join(str(document.get("dayType") or "").split())
    schedule = " ".join(str(document.get("scheduleNote") or "").split())

    title_height = 16.5 * mm
    meal_lines = result.meal_lines or [""]
    meal_size = 8
    meal_leading = 10
    sign_height = max(9.2 * mm, 6 * mm + len(meal_lines) * meal_leading)
    hours_height = 8.2 * mm

    y = top
    header_bottom = top - title_height - sign_height - hours_height
    mid_x = left + width / 2
    third = width / 3
    sign_left = left + third
    sign_right = left + 2 * third
    c.setStrokeColorRGB(0, 0, 0)
    c.setLineWidth(rule)
    c.rect(left, header_bottom, width, top - header_bottom, fill=0, stroke=1)
    c.line(left, top - title_height, right, top - title_height)
    c.line(left, top - title_height - sign_height, right, top - title_height - sign_height)
    c.line(mid_x, top, mid_x, top - title_height)
    c.line(sign_left, top - title_height, sign_left, top - title_height - sign_height)
    c.line(sign_right, top - title_height, sign_right, top - title_height - sign_height)
    c.line(mid_x, top - title_height - sign_height, mid_x, header_bottom)

    _cell_text(
        c,
        f"SHIFT {number}",
        fonts["bold"],
        16,
        left + width / 4,
        y - title_height / 2 - 5,
        "center",
    )
    depot_x = right - 6
    if depot and day_type:
        _cell_text(c, depot, fonts["regular"], 9, depot_x, y - title_height / 2 + 2, "right")
        _cell_text(c, day_type, fonts["regular"], 9, depot_x, y - title_height / 2 - 11, "right")
    elif depot or day_type:
        _cell_text(c, depot or day_type, fonts["regular"], 9, depot_x, y - title_height / 2 - 3, "right")

    y -= title_height
    sign_baseline = y - sign_height / 2 - 3
    cell_pad = 5
    sign_on_label = f"SIGN ON:  {result.header_sign_on}"
    sign_off_label = f"SIGN OFF:  {result.header_sign_off}"
    sign_size = 11
    sign_width = third - cell_pad * 2
    while sign_size > 8 and (
        pdfmetrics.stringWidth(sign_on_label, fonts["bold"], sign_size) > sign_width
        or pdfmetrics.stringWidth(sign_off_label, fonts["bold"], sign_size) > sign_width
    ):
        sign_size -= 0.4
    _cell_text(c, sign_on_label, fonts["bold"], sign_size, left + cell_pad, sign_baseline)
    if result.meal_lines:
        block = len(result.meal_lines) * meal_leading
        meal_width = third - cell_pad * 2
        meal_top = y - (sign_height - block) / 2 - meal_size + 1
        for meal in result.meal_lines:
            size = meal_size
            while size > 6 and pdfmetrics.stringWidth(meal, fonts["bold"], size) > meal_width:
                size -= 0.4
            c.setFillColorRGB(0, 0, 0)
            c.setFont(fonts["bold"], size)
            c.drawString(sign_left + cell_pad, meal_top, meal)
            meal_top -= meal_leading
    _cell_text(c, sign_off_label, fonts["bold"], sign_size, sign_right + cell_pad, sign_baseline)

    y -= sign_height
    hours_label = "HOURS WORKED:"
    if result.hours_display:
        hours_label = f"HOURS WORKED:  {result.hours_display}"
    _cell_text(c, hours_label, fonts["bold"], 10, left + cell_pad, y - hours_height / 2 - 3)
    if schedule:
        _cell_text(c, schedule, fonts["bold"], 10, mid_x + cell_pad, y - hours_height / 2 - 3)

    y -= hours_height
    gap = 4.2 * mm
    body_top = y - gap
    body_bottom = bottom
    body_height = body_top - body_bottom
    c.setLineWidth(rule)
    c.rect(left, body_bottom, width, body_height, fill=0, stroke=1)
    mid = left + width / 2
    c.line(mid, body_bottom, mid, body_top)

    pad = 3.2 * mm
    column_width = width / 2 - pad * 2
    column_top = body_top - 3.2 * mm
    column_height = column_top - (body_bottom + 2.4 * mm)

    overflow = True
    left_lines: list[FlowLine] = []
    right_lines: list[FlowLine] = []
    for scale in (1.0, 0.94, 0.88, 0.82, 0.76, 0.70):
        prepared = flow_lines(document, column_width, scale)
        left_lines, right_lines, overflow = split_columns(prepared, column_height)
        if not overflow:
            break

    _draw_flow(c, left_lines, left + pad, column_top, column_width)
    _draw_flow(c, right_lines, mid + pad, column_top, column_width)

    warning = None
    if overflow:
        warning = "The running sheet does not fit on one page. Shorten it or remove a few lines."
        c.setFillColorRGB(0.7, 0.05, 0.05)
        c.setFont(fonts["bold"], 8)
        c.drawString(left + 4, body_bottom + 3, warning)
        c.setFillColorRGB(0, 0, 0)

    if document.get("showControlled"):
        c.setFillColorRGB(0.86, 0.05, 0.08)
        c.setFont(fonts["bold"], 32)
        c.drawCentredString(left + width / 2, body_bottom - 1, "CONTROLLED")
        c.setFillColorRGB(0, 0, 0)

    c.showPage()
    c.save()
    return buffer.getvalue(), warning
