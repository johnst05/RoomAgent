"""Regression tests for RoomAgent's local rules. No model or network required."""

import json
import unittest
from urllib.error import HTTPError, URLError
from datetime import datetime, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError

from engine import (
    DEFAULT_PREFS, DEFAULT_ZONE, LISTING_FIELDS, Invalid, NoRedirect,
    ai_extract, check_conflicts, enquiry, escape_ics, fingerprint, fold_ics,
    interval, listing, local_time, match, parse_import, prefs, url,
)


class MatchingTests(unittest.TestCase):
    def setUp(self):
        self.room = listing({
            "title": "Room in town", "area": "EH50", "rent": "122.50",
            "period": "weekly", "bills": "19.17", "commute": 25,
        })

    def test_budget_compares_the_same_pennies_as_displayed(self):
        assessment = match(self.room, DEFAULT_PREFS)
        self.assertEqual(assessment["monthly_rent"], 530.83)
        self.assertEqual(assessment["known_total"], 550)
        self.assertEqual(assessment["decision"], "match")
        self.room["bills"] = 19.18
        self.assertEqual(match(self.room, DEFAULT_PREFS)["decision"], "excluded")

    def test_half_pennies_round_up_on_input(self):
        room = listing({"title": "A", "rent": "510.005", "bills": "2.675"})
        self.assertEqual(room["rent"], 510.01)
        self.assertEqual(room["bills"], 2.68)

    def test_area_terms_match_whole_words_in_each_field(self):
        options = dict(DEFAULT_PREFS, excluded="EH5, York", preferred="old   town")
        self.room["title"] = "Room in Yorkshire"
        self.assertEqual(match(self.room, options)["decision"], "match")
        self.room["title"] = "Room near Old Town"
        self.assertIn("Preferred area", match(self.room, options)["reasons"])
        self.room["area"] = "eh5 2ab"
        self.assertEqual(match(self.room, options)["decision"], "excluded")

    def test_currency_uses_existing_amounts_and_localises_question(self):
        room = dict(self.room, bills=None)
        options = prefs(dict(DEFAULT_PREFS, currency="eur"))
        self.assertEqual(options["currency"], "EUR")
        self.assertEqual(match(room, options), match(room, DEFAULT_PREFS))
        self.assertIn("council tax", enquiry(room, DEFAULT_PREFS))
        self.assertNotIn("council tax", enquiry(room, options))
        with self.assertRaises(Invalid):
            prefs(dict(DEFAULT_PREFS, currency="XXX"))


class ImportTests(unittest.TestCase):
    def test_bom_whitespace_blank_fields_and_quoted_csv(self):
        records = parse_import(
            '\ufeffTitle, Rent , Bills, Notes\r\n"Café, flat",300, ,"Two\r\nlines"', "csv"
        )
        self.assertEqual(records[0]["title"], "Café, flat")
        self.assertEqual(records[0]["period"], "monthly")
        self.assertIsNone(records[0]["bills"])
        self.assertEqual(records[0]["notes"], "Two\r\nlines")

    def test_invalid_csv_header_or_row_explains_why(self):
        cases = [
            ("title,rent,Rent\nA,1,2", "duplicate"),
            ("title,rent,bilsl\nA,1,2", "Unknown field"),
            ("title,rent\nA,1\nB,2,3", "Row 2"),
            ("title,rent\nA,1\nB", "Row 2"),
            ("title,rent\nA,1\nB,no", "Row 2: Rent"),
            ('title,rent\n"Bad quote,1', "Invalid CSV"),
        ]
        for value, error in cases:
            with self.subTest(value=value), self.assertRaisesRegex(Invalid, error):
                parse_import(value, "csv")

    def test_json_reports_invalid_record_and_line(self):
        for value, error in [
            ('[{"title":"A","rent":5}, null]', "Row 2"),
            ('[{"title":"A","rent":5,"rent":4}]', "Duplicate JSON field"),
            ('[{"title":"A","rent":5,"status":"draft"}]', "Unknown field"),
            ('[{"title":"A","rent":true}]', "Row 1: Rent"),
            ('[{"title":"A","rent":1e999}]', "Row 1: Rent"),
            (r'[{"title":"\ud800","rent":5}]', "invalid characters"),
            ('[\n{"title":}]', "line 2"),
        ]:
            with self.subTest(value=value), self.assertRaisesRegex(Invalid, error):
                parse_import(value, "json")

    def test_import_limits_and_json_bom(self):
        record = {"title": "Flat", "rent": 333}
        data = "\ufeff" + json.dumps([record] * 100)
        self.assertEqual(len(parse_import(data, "json")), 100)
        with self.assertRaises(Invalid):
            parse_import(json.dumps([record] * 101), "json")
        with self.assertRaises(Invalid):
            parse_import("title,rent\n" + "A,1\n" * 101, "csv")

    def test_duplicate_urls_preserve_case_in_path_and_query(self):
        def key(link):
            return fingerprint({"url": link})

        original = key("https://EXAMPLE.org/Room/?id=Ab#details")
        self.assertEqual(original, key("https://example.org/Room?id=Ab"))
        self.assertNotEqual(original, key("https://example.org/room?id=Ab"))
        self.assertNotEqual(original, key("https://example.org/Room?id=ab"))

    def test_reject_invalid_listing_links(self):
        for value in [
            "https://@example.org", "https://example.org:90000",
            "https://example.org\n/path", "https://exa mple.org",
            "https://example.org\\path", "file:///room",
        ]:
            with self.subTest(value=value), self.assertRaises(Invalid):
                url(value)


class AppointmentTests(unittest.TestCase):
    @patch("engine.ZoneInfo", side_effect=ZoneInfoNotFoundError)
    def test_utc_works_without_database(self, _zone):
        options = prefs(dict(DEFAULT_PREFS, timezone="UTC"))
        start = local_time("2030-06-01T12:00", options["timezone"])
        self.assertEqual(start, datetime(2030, 6, 1, 12, tzinfo=timezone.utc))
        with self.assertRaisesRegex(Invalid, "tzdata"):
            local_time("2030-06-01T12:00", "Europe/London")

    @unittest.skipUnless(DEFAULT_ZONE == "Europe/London", "London time zone unavailable")
    def test_clock_gap_overlap_and_summer_offset(self):
        for day in ("2026-03-29", "2026-10-25"):
            with self.assertRaisesRegex(Invalid, "clock change"):
                local_time(day + "T01:30", "Europe/London")
        self.assertEqual(local_time("2026-06-01T12:00", "Europe/London").hour, 11)

    def test_require_local_date_time_and_exact_whole_minutes(self):
        for start in ("2028-02-30T12:00", "2028-02-01", "2028-02-01T12:00+01:00"):
            with self.subTest(start=start), self.assertRaises(Invalid):
                interval(start, 30, "UTC")
        for duration in (4.999, 10.001, 481, True):
            with self.subTest(duration=duration), self.assertRaises(Invalid):
                interval("2028-02-01T12:00", duration, "UTC")
        with self.assertRaises(Invalid):
            interval("9999-12-31T23:59", 5, "UTC")

    def test_adjacent_viewing_is_allowed(self):
        start, end = interval("2030-02-01T12:00", 30, "UTC")
        viewing = {
            "status": "confirmed", "start_utc": start.isoformat(), "end_utc": end.isoformat()
        }
        state = {"listings": [{"id": "A", "viewing": viewing}], "busy": []}
        check_conflicts(*interval("2030-02-01T12:30", 30, "UTC"), state)
        with self.assertRaisesRegex(Invalid, "another viewing"):
            check_conflicts(*interval("2030-02-01T12:29", 30, "UTC"), state)

    def test_calendar_preserves_unicode_and_escapes_line_breaks(self):
        line = "LOCATION:" + escape_ics("Café, hall\r\n" + "🏠" * 50)
        folded = fold_ics(line)
        self.assertEqual(folded.replace("\r\n ", ""), line)
        self.assertIn(r"Café\, hall\n", line)
        self.assertTrue(all(len(part.encode()) <= 75 for part in folded.split("\r\n")))


class ExtractionTests(unittest.TestCase):
    alert = "Flat in Town. £300.75 per month. Commute 15 minutes."

    @patch("engine.build_opener")
    def test_local_extraction_returns_only_reviewable_fields(self, opener):
        row = {
            "title": "Flat", "rent": 300.75, "area": "Town", "period": "monthly",
            "bills": None, "commute": 15, "deposit": None, "notes": "", "url": "",
        }
        reply = opener.return_value.open.return_value.__enter__.return_value
        result = {"listings": [row]}
        reply.read.return_value = json.dumps({"response": json.dumps(result)}).encode()
        extracted = ai_extract(self.alert, "demo")
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/generate")
        self.assertIsInstance(opener.call_args.args[1], NoRedirect)
        self.assertEqual(extracted, [row])
        self.assertEqual(set(extracted[0]), set(LISTING_FIELDS))

        for invalid in (
            dict(row, rent=-1), dict(row, status="draft"), dict(row, bills=""),
            dict(row, title=None), {"title": "A", "rent": 3},
        ):
            bad = json.dumps({"listings": [invalid]})
            reply.read.return_value = json.dumps({"response": bad}).encode()
            with self.subTest(row=invalid), self.assertRaises(Invalid):
                ai_extract(self.alert, "demo")

    @patch("engine.build_opener")
    def test_missing_price_or_period_skips_model(self, opener):
        for alert in ("Price on request", "Rent £460", "Visit at 2pm", "Deposit £100. Bills £40 pcm."):
            with self.assertRaisesRegex(Invalid, "rent and period"):
                ai_extract(alert, "demo")
        opener.assert_not_called()

    @patch("engine.build_opener")
    def test_check_facts_against_alert(self, opener):
        row = dict(title="Flat", rent=485, period="monthly", area="Town", bills=485,
                   deposit=500, commute=0, url="https://example.org/invented", notes="unverified")
        reply = opener.return_value.open.return_value.__enter__.return_value
        reply.read.return_value = json.dumps({"response": json.dumps({"listings": [row]})}).encode()
        for ending, cost in [
            ("Ask for bills", None), ("Bills £485 weekly", None),
            ("All bills included", 0), ("Not all bills included", None),
            ("Bills included?", None), ("Monthly bills £485", 485),
        ]:
            with self.subTest(ending=ending):
                extracted = ai_extract("Flat in Town. £485 pcm. " + ending, "demo")[0]
                self.assertEqual(extracted, dict(row, bills=cost, url="", notes="", deposit=None, commute=None))
        for alert in ("£485 per week", "£495 monthly", "£485 pcm and £210 weekly"):
            with self.assertRaisesRegex(Invalid, "verify rent"):
                ai_extract(alert, "demo")

    @patch("engine.build_opener")
    def test_two_rooms_keep_separate_facts(self, opener):
        row = dict(title="Flat", area="Town", rent=120, period="weekly", bills=None, deposit=500,
                   commute=18, url="https://example.org/A", notes="")
        second = dict(row, rent=535, period="monthly")
        reply = opener.return_value.open.return_value.__enter__.return_value
        reply.read.return_value = json.dumps({"response": json.dumps({"listings": [row, second]})}).encode()
        text = ("Town flat £120/week. Bills included. Deposit £500. 18 min commute. https://example.org/A\n"
                "Town flat £535 pcm. Ask for details.")
        result = ai_extract(text, "demo")
        self.assertEqual(result, [dict(row, bills=0), dict(second, deposit=None, commute=None, url="")])

    @patch("engine.build_opener")
    def test_service_errors_are_actionable(self, opener):
        for exc, hint in (
            (TimeoutError(), "timed out"),
            (URLError(ConnectionRefusedError()), "Cannot reach"),
            (HTTPError("http://localhost", 404, "", {}, None), "ollama list"),
        ):
            opener.return_value.open.side_effect = exc
            with self.assertRaisesRegex(Invalid, hint):
                ai_extract(self.alert, "demo")

    @patch("engine.build_opener")
    def test_no_partial_extraction(self, opener):
        reply = opener.return_value.open.return_value.__enter__.return_value
        reply.read.return_value = b'{"response":"{}","done_reason":"length"}'
        with self.assertRaisesRegex(Invalid, "before finishing"):
            ai_extract(self.alert, "demo")


if __name__ == "__main__":
    unittest.main()
