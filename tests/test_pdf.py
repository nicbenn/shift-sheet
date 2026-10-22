import unittest

import pymupdf

from shift_sheet.pdf import render_pdf
from shift_sheet.server import create_app


TEMPLATE = {
    "shiftNumber": "2801",
    "depot": "Klemzig Depot",
    "dayType": "Weekends",
    "scheduleNote": "13/10/2018 - SPECIAL",
    "showClosingNote": False,
    "showControlled": False,
    "duties": [{
        "signOn": "0555",
        "signOff": "",
        "lines": [
            {"type": "note", "style": "instruction", "text": "Take a Staff Car & depart Klemzig Depot at 0605 to"},
            {"type": "route", "route": "281X", "codeLabel": "Stc", "code": "3961", "trip": "01", "block": "280"},
            {"type": "point", "name": "Fourth Avenue 20", "time": "0605"},
            {"type": "point", "name": "Light Square", "time": "0630", "underline": True},
        ],
        "breaksAfter": [],
    }],
}


class PdfTests(unittest.TestCase):
    def test_template_text_is_in_both_places(self):
        pdf, warning = render_pdf(TEMPLATE)
        self.assertIsNone(warning)
        text = pymupdf.open(stream=pdf, filetype="pdf")[0].get_text()
        self.assertIn("SHIFT 2801", text)
        self.assertIn("Klemzig Depot", text)
        self.assertIn("Weekends", text)
        self.assertIn("SIGN ON", text)
        self.assertIn("SIGN OFF", text)
        self.assertIn("0555", text)
        self.assertIn("HOURS WORKED", text)
        self.assertIn("13/10/2018 - SPECIAL", text)
        self.assertIn("Sign On", text)
        self.assertNotIn("Depot Finish", text)
        self.assertIn("Route: 281X - Stc: 3961 - Trip: 01 - Block: 280 -", text)
        self.assertIn("Fourth Avenue 20", text)
        self.assertGreaterEqual(text.count("0555"), 2)

    def test_header_dividers_are_centred_and_the_sign_row_is_split_in_thirds(self):
        pdf, _warning = render_pdf(TEMPLATE)
        page = pymupdf.open(stream=pdf, filetype="pdf")[0]
        verticals = []
        for drawing in page.get_drawings():
            for item in drawing["items"]:
                if item[0] != "l":
                    continue
                start, end = item[1], item[2]
                if abs(start.x - end.x) > 1:
                    continue
                if max(start.y, end.y) > 160:
                    continue
                verticals.append((round(start.x, 1), round(min(start.y, end.y), 1), round(max(start.y, end.y), 1)))
        outer = next(
            item[1] for drawing in page.get_drawings() for item in drawing["items"] if item[0] == "re" and item[1].y0 < 40
        )
        mid = round((outer.x0 + outer.x1) / 2, 1)
        third = round(outer.x0 + (outer.x1 - outer.x0) / 3, 1)
        two_thirds = round(outer.x0 + 2 * (outer.x1 - outer.x0) / 3, 1)
        xs = {line[0] for line in verticals}
        self.assertIn(mid, xs)
        self.assertIn(third, xs)
        self.assertIn(two_thirds, xs)
        top_and_bottom = [line for line in verticals if line[0] == mid]
        self.assertEqual(len(top_and_bottom), 2)
        middle = sorted(line[0] for line in verticals if line[0] != mid)
        self.assertEqual(middle, [third, two_thirds])

    def test_sign_off_is_repeated_as_depot_finish(self):
        sheet = {
            "shiftNumber": "1403",
            "depot": "Newton Depot",
            "dayType": "Weekdays",
            "scheduleNote": "- School Term from 20 July 2026",
            "showClosingNote": True,
            "duties": [
                {"signOn": "0601", "signOff": "0844", "lines": [{"type": "point", "name": "Gorge Rd 34", "time": "0616"}], "breaksAfter": []},
                {"signOn": "1336", "signOff": "1813", "lines": [{"type": "point", "name": "Stradbroke Rd 30", "time": "1345"}], "breaksAfter": []},
            ],
        }
        pdf, _warning = render_pdf(sheet)
        text = pymupdf.open(stream=pdf, filetype="pdf")[0].get_text()
        self.assertIn("7.20", text)
        self.assertIn("0601 1336", text)
        self.assertIn("0844 1813", text)
        self.assertGreaterEqual(text.count("0844"), 2)
        self.assertGreaterEqual(text.count("1813"), 2)
        self.assertIn("Please Close all Doors", text)

    def test_column_break_moves_a_line_to_the_right(self):
        sheet = {
            "shiftNumber": "1",
            "duties": [{
                "signOn": "0800",
                "signOff": "1600",
                "lines": [
                    {"type": "point", "name": "Left Side Stop", "time": "0810"},
                    {"type": "column"},
                    {"type": "point", "name": "Right Side Stop", "time": "1500"},
                ],
            }],
        }
        pdf, warning = render_pdf(sheet)
        self.assertIsNone(warning)
        page = pymupdf.open(stream=pdf, filetype="pdf")[0]
        left = page.search_for("Left Side Stop")
        right = page.search_for("Right Side Stop")
        self.assertTrue(left and right)
        self.assertLess(left[0].x0, page.rect.width / 2)
        self.assertGreater(right[0].x0, page.rect.width / 2)

    def test_meal_bar_and_controlled_mark(self):
        sheet = {
            "shiftNumber": "1026A",
            "showControlled": True,
            "duties": [{
                "signOn": "0754",
                "signOff": "1816",
                "lines": [{"type": "break", "start": "1229", "end": "1339", "place": "Newton Depot"}],
            }],
        }
        pdf, _warning = render_pdf(sheet)
        text = pymupdf.open(stream=pdf, filetype="pdf")[0].get_text()
        self.assertIn("9.12", text)
        self.assertIn("MEAL : 1229 - 1339 Newton Depot", text)
        self.assertIn("Meal from 1229 to 1339 at Newton Depot", text)
        self.assertIn("CONTROLLED", text)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def test_compute_and_preview(self):
        response = self.client.post("/api/compute", json={"duties": [{"signOn": "0701", "signOff": "1134"}, {"signOn": "1533", "signOff": "1858"}]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["hoursDisplay"], "7.58")

        preview = self.client.post("/api/preview?format=png", json=TEMPLATE)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.mimetype, "image/png")
        self.assertTrue(preview.data.startswith(b"\x89PNG"))

        bad = self.client.post("/api/compute", json={"duties": [{"signOn": "2560", "signOff": "0900"}]})
        self.assertEqual(bad.status_code, 400)


if __name__ == "__main__":
    unittest.main()
