"""Exercise the browser's HTTP API against a disposable local workspace."""

import json
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from app import Store, handler


class LocalServerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "workspace.json"
        self.store = Store(self.path)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(self.store, None))
        self.addCleanup(server.server_close)
        self.address = server.server_address
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def request(self, path, body=None, *, headers=None, expected=200):
        method = "GET" if body is None else "POST"
        with closing(HTTPConnection(*self.address, timeout=5)) as connection:
            connection.request(method, path, body, headers or {})
            with connection.getresponse() as response:
                content = response.read()
                self.assertEqual(response.status, expected, content[:300])
                if (
                    response.headers.get_content_type() == "application/json"
                    and "Content-Disposition" not in response.headers
                ):
                    content = json.loads(content)
                return response.headers, content

    def post(self, action, data, expected=200, *, revision=None):
        headers = {"Content-Type": "application/json", "X-RoomAgent": "local-v1"}
        if revision is not None:
            headers["X-Workspace-Revision"] = revision
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        _, result = self.request(
            "/api/" + action, body, headers=headers, expected=expected
        )
        if expected != 200:
            self.assertTrue(result["error"])
            return result
        return result["state"]

    def listings(self):
        _, state = self.request("/api/state")
        return state["listings"]

    def test_dashboard_and_state(self):
        for path in ("/", "/style.css", "/ui.js", "/street.svg"):
            headers, content = self.request(path)
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            self.assertTrue(content)
        headers, state = self.request("/api/state")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(state["listings"], [])
        self.request("/data/workspace.json", expected=404)

    def test_reject_foreign_host_origin_and_missing_header(self):
        self.request("/api/state", headers={"Host": "other.invalid"}, expected=403)
        headers = {"Content-Type": "application/json"}
        # The server rejects headers before reading the body. Unread request
        # bytes can cause a connection reset on Windows before the 403 arrives.
        self.request("/api/samples", b"", headers=headers, expected=403)
        headers["X-RoomAgent"] = "local-v1"
        self.request(
            "/api/samples",
            b"",
            headers={**headers, "Content-Type": "text/plain"},
            expected=403,
        )
        headers["Origin"] = "https://other.invalid"
        self.request("/api/samples", b"", headers=headers, expected=403)
        self.assertEqual(self.listings(), [])
        headers["Origin"] = f"http://127.0.0.1:{self.address[1]}"
        self.request("/api/samples", b"{}", headers=headers)

    def test_invalid_requests_do_not_partially_import(self):
        headers = {"Content-Type": "application/json", "X-RoomAgent": "local-v1"}
        for body in (b"{", b"[]", b"\xff"):
            with self.subTest(body=body):
                self.request("/api/samples", body, headers=headers, expected=400)
        batch = {"format": "csv", "input": "title,rent\nFirst,500\nSecond,bad"}
        self.post("import", batch, 400)
        self.assertEqual(self.listings(), [])

    def test_unicode_survives_reload(self):
        title = "Café 静かな部屋"
        self.post("single", {"title": title, "rent": 420})
        self.assertEqual(self.listings()[0]["title"], title)
        self.assertEqual(Store(self.path).state["listings"][0]["title"], title)

    def test_backup_reopens_as_a_workspace(self):
        room = self.post("samples", {})["listings"][0]
        ref = {"id": room["id"]}
        draft = "¿Puedo visitar la habitación el sábado?"
        self.post("draft", ref)
        self.post("save_draft", dict(ref, draft=draft))
        self.post("edit", dict(ref, rent=115))
        self.post("busy", {"start": "2030-02-01T09:00", "duration": 45})
        headers, backup = self.request("/api/backup")
        self.assertEqual(headers.get_content_type(), "application/json")
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        path = self.path.with_name("restored.json")
        path.write_bytes(backup)
        restored = Store(path)
        self.assertEqual(restored.state, self.store.state)
        self.assertEqual(restored.find(room["id"])["draft"], draft)
        self.assertEqual(restored.find(room["id"])["rent"], 115)

    def test_stale_tab_cannot_overwrite_newer_changes(self):
        _, first = self.request("/api/state")
        updated = self.post("samples", {}, revision=first["revision"])
        self.post("reset", {"confirm": True}, 409, revision=first["revision"])
        self.assertEqual(self.listings(), updated["listings"])
        reset = self.post("reset", {"confirm": True}, revision=updated["revision"])
        self.assertEqual(reset["listings"], [])

    def test_viewing_lifecycle_and_two_way_conflicts(self):
        room = {
            "title": "Fictional room",
            "rent": 420,
            "area": "Town",
            "bills": 0,
            "commute": 10,
        }
        listing = self.post("single", room)["listings"][0]
        ref = {"id": listing["id"]}
        calendar = "/api/calendar?id=" + listing["id"]
        self.request(calendar, expected=400)
        draft = self.post("draft", ref)["listings"][0]["draft"]
        self.post("record_sent", dict(ref, draft=draft, confirmed=True))
        self.post("reply", dict(ref, reply="Yes, see you then."))

        day = datetime.now(timezone.utc).date() + timedelta(days=7)
        slot = {"start": f"{day}T12:00", "duration": 30}
        appointment = dict(ref, **slot, location="2 Café Road", confirmed=True)
        block = self.post("busy", slot)["busy"][0]
        self.post("viewing", appointment, 400)
        self.post("remove_busy", {"id": block["id"]})
        self.post("viewing", appointment)
        self.post("busy", slot, 400)

        headers, content = self.request(calendar)
        self.assertEqual(headers.get_content_type(), "text/calendar")
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertIn("LOCATION:2 Café Road\r\n".encode(), content)
        self.post("cancel_viewing", dict(ref, confirmed=True))
        self.request(calendar, expected=400)
        self.post("busy", slot)

    def test_failed_write_rolls_back_and_server_recovers(self):
        before = self.post("samples", {})["listings"]
        with patch.object(self.store, "save", side_effect=OSError("disk full")):
            self.post("reset", {"confirm": True}, 500)
        self.assertEqual(self.listings(), before)
        self.assertEqual(Store(self.path).snapshot()["listings"], before)
        self.post("reset", {}, 400)
        self.assertEqual(self.listings(), before)
        self.assertEqual(self.post("reset", {"confirm": True})["listings"], [])
        self.assertEqual(Store(self.path).state["listings"], [])
