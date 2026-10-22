import unittest

from shift_sheet.model import SheetError, compute, format_hours, parse_time


def duty(sign_on, sign_off, lines=None, breaks_after=None):
    return {
        "signOn": sign_on,
        "signOff": sign_off,
        "lines": lines or [],
        "breaksAfter": breaks_after or [],
    }


class TimeTests(unittest.TestCase):
    def test_accepts_sheet_times(self):
        self.assertEqual(parse_time("0555"), 5 * 60 + 55)
        self.assertEqual(parse_time("555"), 5 * 60 + 55)
        self.assertEqual(parse_time("05:55"), 5 * 60 + 55)

    def test_blank_and_unfinished_are_empty(self):
        self.assertIsNone(parse_time(""))
        self.assertIsNone(parse_time("----"))
        self.assertIsNone(parse_time("05"))

    def test_rejects_impossible_times(self):
        with self.assertRaises(SheetError):
            parse_time("2560")
        with self.assertRaises(SheetError):
            parse_time("1260")

    def test_hours_are_hours_and_minutes(self):
        self.assertEqual(format_hours(7 * 60 + 58), "7.58")
        self.assertEqual(format_hours(7 * 60 + 5), "7.05")
        self.assertEqual(format_hours(9 * 60 + 12), "9.12")


class HoursTests(unittest.TestCase):
    def test_split_shift_matches_1403(self):
        result = compute({
            "duties": [duty("0601", "0844"), duty("1336", "1813")],
        })
        self.assertEqual(result.hours_display, "7.20")
        self.assertEqual(result.header_sign_on, "0601 1336")
        self.assertEqual(result.header_sign_off, "0844 1813")

    def test_split_shift_matches_1426w(self):
        result = compute({
            "duties": [duty("0701", "1134"), duty("1533", "1858")],
        })
        self.assertEqual(result.hours_display, "7.58")
        self.assertEqual(result.hours_words, "7 hours 58 minutes")

    def test_meal_inside_a_duty_is_removed(self):
        result = compute({
            "duties": [duty("0754", "1816", lines=[{
                "type": "break", "start": "1229", "end": "1339", "place": "Newton Depot",
            }])],
        })
        self.assertEqual(result.hours_display, "9.12")
        self.assertEqual(result.meal_lines, ["MEAL : 1229 - 1339 Newton Depot"])
        self.assertEqual(result.breaks[0].kind, "meal")
        self.assertEqual(result.breaks[0].effect, "unpaid")

    def test_crib_inside_a_duty_stays_paid(self):
        result = compute({
            "duties": [duty("0800", "1600", lines=[{
                "type": "break", "start": "1000", "end": "1015", "place": "Paradise",
            }])],
        })
        self.assertEqual(result.hours_display, "8.00")
        self.assertEqual(result.breaks[0].kind, "crib")
        self.assertEqual(result.meal_lines, [])

    def test_crib_between_duties_is_added(self):
        result = compute({
            "duties": [duty("0800", "1200", breaks_after=[{
                "start": "1200", "end": "1215", "place": "Depot",
            }]), duty("1300", "1700")],
        })
        self.assertEqual(result.hours_display, "8.15")
        self.assertEqual(result.breaks[0].effect, "paid")

    def test_meal_between_duties_is_not_removed_twice(self):
        result = compute({
            "duties": [duty("0800", "1200", breaks_after=[{
                "start": "1200", "end": "1300", "place": "Depot",
            }]), duty("1300", "1700")],
        })
        self.assertEqual(result.hours_display, "8.00")
        self.assertEqual(result.breaks[0].minutes_applied, 0)

    def test_thirty_minutes_is_a_meal_and_twenty_nine_is_a_crib(self):
        meal = compute({"duties": [duty("0800", "1600", lines=[{"type": "break", "start": "1200", "end": "1230"}])]})
        crib = compute({"duties": [duty("0800", "1600", lines=[{"type": "break", "start": "1200", "end": "1229"}])]})
        self.assertEqual(meal.hours_display, "7.30")
        self.assertEqual(crib.hours_display, "8.00")

    def test_partial_meal_overlap_removes_only_the_overlap(self):
        result = compute({
            "duties": [duty("0800", "1200", lines=[{"type": "break", "start": "1130", "end": "1230"}])],
        })
        self.assertEqual(result.hours_display, "3.30")

    def test_overnight_duty(self):
        result = compute({"duties": [duty("2200", "0130")]})
        self.assertEqual(result.hours_display, "3.30")

    def test_missing_sign_off_leaves_hours_blank(self):
        result = compute({"duties": [duty("0555", "")]})
        self.assertEqual(result.hours_display, "")
        self.assertEqual(result.header_sign_on, "0555")
        self.assertEqual(result.header_sign_off, "----")
        self.assertTrue(result.warnings)

    def test_overlapping_parts_are_warned(self):
        result = compute({"duties": [duty("0800", "1200"), duty("1100", "1500")]})
        self.assertTrue(any("overlap" in warning for warning in result.warnings))


if __name__ == "__main__":
    unittest.main()
