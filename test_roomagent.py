"""Offline workflow, workspace compatibility and input validation tests."""

import json
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

from engine import (
    DEFAULT_ZONE,
    Invalid,
    calendar_file,
    fold_ics,
    local_time,
    number,
    parse_import,
    url,
)
from workspace import Changed, Store


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state.json"
        self.store = Store(self.path)
        self.store.state["preferences"]["timezone"] = "UTC"
        self.store.dispatch("samples", {})
        self.room = self.store.state["listings"][0]
        self.day = datetime.now(timezone.utc).date() + timedelta(days=5)
        self.appointment = {
            "id": self.room["id"],
            "start": f"{self.day}T12:00",
            "duration": 30,
            "location": "Example; address",
            "confirmed": True,
        }

    def record_reply(self):
        ref = {"id": self.room["id"]}
        self.store.dispatch("draft", ref)
        self.store.dispatch(
            "record_sent", dict(ref, draft=self.room["draft"], confirmed=True)
        )
        self.store.dispatch("reply", dict(ref, reply="Fictional viewing agreed."))

    def test_sample_assessments(self):
        rows = self.store.snapshot()["listings"]
        self.assertEqual(len(rows), 4)
        decisions = [row["assessment"]["decision"] for row in rows]
        self.assertEqual(decisions, ["match", "review", "excluded", "excluded"])
        self.assertEqual(rows[0]["assessment"]["monthly_rent"], 520)
        self.assertEqual(rows[0]["assessment"]["known_total"], 545)

    def test_unknown_bills_require_review(self):
        rows = self.store.snapshot()["listings"]
        room = next(row for row in rows if row["bills"] is None)
        self.assertIsNone(room["assessment"]["known_total"])
        self.assertEqual(room["assessment"]["decision"], "review")

    def test_reloading_samples_skips_duplicates(self):
        original = deepcopy(self.store.state["listings"])
        self.store.dispatch("samples", {})
        self.assertEqual(self.store.state["listings"], original)

    def test_viewing_requires_a_recorded_reply(self):
        with self.assertRaises(Invalid):
            self.store.dispatch("viewing", self.appointment)
        self.assertIsNone(self.room["viewing"])

    def test_recording_an_enquiry_requires_confirmation(self):
        ref = {"id": self.room["id"]}
        self.store.dispatch("draft", ref)
        with self.assertRaises(Invalid):
            self.store.dispatch("record_sent", dict(ref, draft="Test message"))
        self.assertEqual(self.room["status"], "draft")

    def test_calendar_workflow(self):
        self.record_reply()
        self.store.dispatch("viewing", self.appointment)
        event = calendar_file(self.room)
        self.assertIn("DEMO - Room viewing", event)
        self.assertIn(r"LOCATION:Example\; address", event)
        self.assertIn(f"DTSTART:{self.day:%Y%m%d}T120000Z", event)

        original_id = self.room["viewing"]["id"]
        self.store.dispatch("viewing", dict(self.appointment, duration=45))
        self.assertEqual(self.room["viewing"]["id"], original_id)
        self.assertIn(f"DTEND:{self.day:%Y%m%d}T124500Z", calendar_file(self.room))

        self.store.dispatch(
            "cancel_viewing", {"id": self.room["id"], "confirmed": True}
        )
        with self.assertRaises(Invalid):
            calendar_file(self.room)

    def test_busy_conflict(self):
        self.record_reply()
        block = {"start": self.appointment["start"], "duration": 60}
        self.store.dispatch("busy", block)
        with self.assertRaisesRegex(Invalid, "busy"):
            self.store.dispatch("viewing", self.appointment)

    def test_edit_preserves_identity_history_and_example_marker(self):
        self.record_reply()
        self.store.dispatch("viewing", self.appointment)
        expected = deepcopy(self.room)
        expected.update(title="Updated example", bills=20)
        changes = {"id": self.room["id"], "title": "Updated example", "bills": 20}
        self.store.apply("edit", changes)
        saved = Store(self.path)
        self.assertEqual(len(saved.state["listings"]), 4)
        self.assertEqual(saved.find(expected["id"]), expected)

    def test_edit_cannot_create_a_duplicate(self):
        self.store.save()
        before = self.path.read_bytes()
        other = self.store.state["listings"][1]
        fields = ("title", "area", "rent", "period", "url")
        changes = {key: other[key] for key in fields}
        with self.assertRaisesRegex(Invalid, "already exists"):
            self.store.apply("edit", dict(changes, id=self.room["id"]))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.store.state, Store(self.path).state)

    def test_save_and_reload(self):
        self.store.save()
        self.assertEqual(Store(self.path).state, self.store.state)

    def test_another_instance_cannot_silently_overwrite_saved_data(self):
        self.store.save()
        other = Store(self.path)
        other.apply("single", {"title": "Later entry", "rent": 250})
        with self.assertRaises(Changed):
            self.store.apply("reset", {"confirm": True})
        self.assertEqual(Store(self.path).state, other.state)
        self.assertEqual(len(self.store.state["listings"]), 4)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_v01_file_keeps_preferences_and_history_and_defaults_to_gbp(self):
        self.record_reply()
        legacy = deepcopy(self.store.state)
        legacy["preferences"] = {
            "budget": 620,
            "commute": 40,
            "excluded": "West",
            "preferred": "North, East",
            "name": "Zoë",
            "timezone": "Europe/London",
        }
        original = json.dumps(legacy, ensure_ascii=False).encode("utf-8")
        self.path.write_bytes(original)
        loaded = Store(self.path)
        self.assertEqual(self.path.read_bytes(), original)
        expected = dict(legacy["preferences"], currency="GBP")
        self.assertEqual(loaded.state["preferences"], expected)
        self.assertEqual(loaded.state["listings"], legacy["listings"])
        loaded.save()
        self.assertEqual(Store(self.path).state, loaded.state)

    def test_invalid_workspace_is_never_overwritten(self):
        broken = deepcopy(self.store.state)
        broken["listings"][0]["rent"] = -1
        for content in (b'{"listings":', b"{}", json.dumps(broken).encode()):
            with self.subTest(content=content[:50]):
                self.path.write_bytes(content)
                with self.assertRaisesRegex(Invalid, "Cannot read workspace"):
                    Store(self.path)
                self.assertEqual(self.path.read_bytes(), content)


class InputTests(unittest.TestCase):
    def test_invalid_input(self):
        for value in (-1, "NaN", "inf", True):
            with self.subTest(value=value), self.assertRaises(Invalid):
                number(value, "rent")
        with self.assertRaises(Invalid):
            url("javascript:alert(1)")
        with self.assertRaises(Invalid):
            parse_import('{"title":"x"}', "json")

    @unittest.skipUnless(
        DEFAULT_ZONE == "Europe/London", "London time zone unavailable"
    )
    def test_ambiguous_local_time(self):
        with self.assertRaises(Invalid):
            local_time("2026-10-25T01:30", "Europe/London")

    def test_csv_preserves_blank_bills(self):
        rows = parse_import(
            "title,area,rent,period,bills,commute\nExample,Trinity,120,weekly,,20",
            "csv",
        )
        self.assertIsNone(rows[0]["bills"])
        self.assertEqual(rows[0]["rent"], 120)

    def test_fold_ics_counts_utf8_bytes(self):
        lines = fold_ics("DESCRIPTION:" + "é" * 90).split("\r\n")
        self.assertTrue(all(len(line.encode("utf-8")) <= 75 for line in lines))


if __name__ == "__main__":
    unittest.main()
