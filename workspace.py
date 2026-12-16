"""Local workspace persistence and the listing workflow."""

import copy
import json
import os
import re
import tempfile
import threading
import uuid
from datetime import datetime
from pathlib import Path

from engine import (
    CURRENCIES, DEFAULT_PREFS, LISTING_FIELDS, Invalid, check_conflicts,
    confirm_view, enquiry, fingerprint, interval, listing, match, parse_import,
    prefs, sample_listings, text, zone_info,
)


class Changed(Exception):
    """The user needs to review a newer version before saving."""


def init_state():
    return {"preferences": DEFAULT_PREFS.copy(), "listings": [], "busy": []}


def file_version(path):
    """Notice a backup restore or a change by a second instance between saves."""
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_ino, stat.st_mtime_ns, stat.st_size


def validate_slot(slot):
    start = datetime.fromisoformat(slot["start_utc"])
    end = datetime.fromisoformat(slot["end_utc"])
    if start.tzinfo is None or end.tzinfo is None or start >= end:
        raise Invalid("Invalid calendar interval")


def read_workspace(path):
    """Validate saved records without discarding workflow history from v0.1."""
    state = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(state["listings"], list) or not isinstance(state["busy"], list):
        raise Invalid("Expected listing and busy lists")
    options = state["preferences"]
    options.setdefault("currency", "GBP")
    # Keep the saved zone even on a device without its time zone database.
    zone = text(options["timezone"], "Time zone", 80, True)
    state["preferences"] = dict(prefs(dict(options, timezone="UTC")), timezone=zone)
    ids = set()

    def check_id(item):
        key = item["id"]
        if not re.fullmatch("[0-9a-f]{32}", key) or key in ids:
            raise Invalid("Invalid or repeated record ID")
        ids.add(key)

    for block in state["busy"]:
        check_id(block)
        validate_slot(block)
    for row in state["listings"]:
        check_id(row)
        clean = listing({key: row[key] for key in LISTING_FIELDS})
        row.update({key: clean[key] for key in LISTING_FIELDS})
        if not isinstance(row["example"], bool):
            raise Invalid("Invalid example marker")
        if row["status"] not in {"new", "draft", "enquiry_recorded", "reply_recorded", "viewing_confirmed"}:
            raise Invalid("Invalid listing status")
        text(row["draft"], "Draft", 3000)
        text(row["reply"], "Reply", 4000)
        view = row["viewing"]
        if view is not None:
            check_id(view)
            validate_slot(view)
            text(view["location"], "Location", 300, True)
            if view["status"] not in {"confirmed", "cancelled"} or not datetime.fromisoformat(view["updated"]).tzinfo:
                raise Invalid("Invalid viewing")
        if (row["status"] == "viewing_confirmed") != bool(view and view["status"] == "confirmed"):
            raise Invalid("Inconsistent viewing status")
    return state


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.revision = uuid.uuid4().hex
        self.version = file_version(self.path)
        try:
            self.state = read_workspace(self.path) if self.version is not None else init_state()
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
            raise Invalid(
                f"Cannot read workspace {self.path}. The file is unchanged. "
                "Check your backup or start with --data data/new-workspace.json."
            ) from exc

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.path.parent, delete=False
        )
        temp = Path(handle.name)
        try:
            with handle:
                json.dump(self.state, handle, ensure_ascii=False, indent=2, allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            if file_version(self.path) != self.version:
                raise Changed("The workspace file changed on disk. Copy any edits and restart RoomAgent.")
            version = file_version(temp)
            os.replace(temp, self.path)
            self.version = version
        finally:
            temp.unlink(missing_ok=True)

    def apply(self, action, data, revision=None):
        """Handle one mutation with rollback. The HTTP handler holds the lock."""
        if revision is not None and revision != self.revision:
            raise Changed("This workspace changed in another tab. Copy any edits, then reload the page.")
        previous = copy.deepcopy(self.state)
        try:
            message = self.dispatch(action, data)
            self.save()
        except Exception:
            self.state = previous
            raise
        self.revision = uuid.uuid4().hex
        return message

    def add(self, rows):
        existing = {fingerprint(r) for r in self.state["listings"]}
        count = 0
        for row in rows:
            key = fingerprint(row)
            if key not in existing:
                self.state["listings"].append(row)
                existing.add(key)
                count += 1
        return f"Added {count}. Skipped {len(rows) - count} duplicates."

    def find(self, key):
        for row in self.state["listings"]:
            if row["id"] == key:
                return row
        raise Invalid("Listing not found.")

    def check_duplicate(self, candidate, skip=None):
        key = fingerprint(candidate)
        for row in self.state["listings"]:
            if row["id"] != skip and fingerprint(row) == key:
                raise Invalid("This listing already exists. Edit the saved listing or check the details.")

    def dispatch(self, action, data):
        state = self.state
        options = state["preferences"]
        if action == "preferences":
            state["preferences"] = prefs(data)
            return "Preferences saved."
        if action == "import":
            return self.add(parse_import(data.get("input"), data.get("format")))
        if action == "single":
            row = listing(data)
            self.check_duplicate(row)
            state["listings"].append(row)
            return "Listing added."
        if action == "samples":
            return self.add(sample_listings())
        if action == "reset":
            if data.get("confirm") is not True:
                raise Invalid("Confirm reset.")
            self.state = init_state()
            return "Local workspace cleared."
        if action == "busy":
            start, end = interval(data.get("start"), data.get("duration"), options["timezone"])
            check_conflicts(start, end, state)
            state["busy"].append({
                "id": uuid.uuid4().hex, "start_utc": start.isoformat(), "end_utc": end.isoformat()
            })
            return "Busy time added."
        if action == "remove_busy":
            for block in state["busy"]:
                if block["id"] == data.get("id"):
                    state["busy"].remove(block)
                    return "Busy time removed."
            raise Invalid("Busy time not found.")

        row = self.find(data.get("id"))
        status = row["status"]
        if action == "edit":
            updated = listing({key: data.get(key, row[key]) for key in LISTING_FIELDS})
            self.check_duplicate(updated, skip=row["id"])
            row.update({key: updated[key] for key in LISTING_FIELDS})
            return "Listing updated. Existing messages and bookings are unchanged."
        if action == "draft":
            if match(row, options)["decision"] == "excluded":
                raise Invalid("This room is excluded by your preferences.")
            row["draft"] = enquiry(row, options)
            row["status"] = "draft"
            return "Draft ready. Nothing has been sent."
        if action in {"save_draft", "record_sent"}:
            if status != "draft":
                raise Invalid("Prepare an enquiry first.")
            if action == "record_sent" and data.get("confirmed") is not True:
                raise Invalid("Confirm you manually sent the reviewed message.")
            row["draft"] = text(data.get("draft"), "Enquiry", 3000, True)
            if action == "save_draft":
                return "Draft saved locally."
            row["status"] = "enquiry_recorded"
            return "Manual enquiry recorded."
        if action == "reply":
            if status not in {"enquiry_recorded", "reply_recorded"}:
                raise Invalid("Record the manual enquiry first.")
            row["reply"] = text(data.get("reply"), "Reply", 4000, True)
            row["status"] = "reply_recorded"
            return "Reply saved."
        if action == "viewing":
            row["viewing"] = confirm_view(row, state, data)
            row["status"] = "viewing_confirmed"
            return "Viewing recorded. Download the event to add it to your calendar."
        if action == "cancel_viewing":
            if status != "viewing_confirmed" or data.get("confirmed") is not True:
                raise Invalid("Confirm local cancellation.")
            row["viewing"]["status"] = "cancelled"
            row["status"] = "reply_recorded"
            return "Viewing cancelled locally. Remove any imported calendar event yourself."
        if action == "delete":
            if data.get("confirmed") is not True:
                raise Invalid("Confirm deletion.")
            state["listings"].remove(row)
            return "Listing removed."
        raise Invalid("Unknown action.")

    def snapshot(self, model=None):
        options = self.state["preferences"]
        rows = [dict(row, assessment=match(row, options)) for row in self.state["listings"]]
        rows.sort(key=lambda row: (
            -row["assessment"]["priority"], row["assessment"]["monthly_rent"]
        ))
        try:
            zone_info(options["timezone"])
            warning = ""
        except Invalid as exc:
            warning = str(exc)
        return dict(
            self.state, listings=rows, ai_model=model, revision=self.revision,
            currencies=CURRENCIES, zone_warning=warning,
        )
