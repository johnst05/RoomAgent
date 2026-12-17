"""Run the local RoomAgent dashboard with Python 3.10 or newer."""

import argparse
import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

if sys.version_info < (3, 10):
    sys.exit("RoomAgent needs Python 3.10 or newer. Check python --version.")

from engine import Invalid, ai_extract, calendar_file
from workspace import Changed, Store

ROOT = Path(__file__).resolve().parent
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/ui.js": ("ui.js", "text/javascript; charset=utf-8"),
    "/street.svg": ("street.svg", "image/svg+xml"),
}
MAX_REQUEST_BYTES = 384_000  # Room for 60,000 characters plus JSON escaping.


def handler(store, model):
    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def send(self, body, content_type="application/json", status=200, attachment=None):
            if not isinstance(body, bytes):
                body = json.dumps(body, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; object-src 'none'; base-uri 'none'; "
                "form-action 'none'; frame-ancestors 'none'",
            )
            if attachment:
                self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
            try:
                self.end_headers()
                self.wfile.write(body)
            except ConnectionError:
                # The browser may have stopped waiting for a slow extraction.
                self.close_connection = True

        def local_request(self):
            port = self.server.server_port
            host = self.headers.get("Host", "").lower()
            origin = self.headers.get("Origin")
            return (
                host in {f"127.0.0.1:{port}", f"localhost:{port}"}
                and (origin is None or origin.lower() == "http://" + host)
                and self.headers.get("Sec-Fetch-Site") != "cross-site"
            )

        def do_GET(self):
            if not self.local_request():
                return self.send({"error": "Loopback access only."}, status=403)
            try:
                target = urlsplit(self.path)
                if target.path in STATIC:
                    filename, mime = STATIC[target.path]
                    return self.send((ROOT / filename).read_bytes(), mime)
                # Materialise a consistent response, then release the lock before socket I/O.
                with store.lock:
                    if target.path == "/api/state":
                        result = json.dumps(store.snapshot(model)).encode()
                        return_type, attachment = "application/json", None
                    elif target.path == "/api/calendar":
                        key = parse_qs(target.query).get("id", [""])[0]
                        result = calendar_file(store.find(key)).encode()
                        return_type = "text/calendar; charset=utf-8"
                        attachment = "roomagent-viewing.ics"
                    elif target.path == "/api/backup":
                        result = json.dumps(store.state, ensure_ascii=False, indent=2).encode()
                        return_type, attachment = "application/json", "roomagent-backup.json"
                    else:
                        return self.send({"error": "Not found."}, status=404)
                self.send(result, return_type, attachment=attachment)
            except ValueError as exc:
                self.send({"error": str(exc)}, status=400)
            except OSError:
                self.send({"error": "Could not read the requested file."}, status=500)

        def read_json(self):
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= MAX_REQUEST_BYTES:
                raise Invalid("Request too large or empty.")
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
                raise Invalid("Expected a valid UTF-8 JSON object.") from exc
            if not isinstance(data, dict):
                raise Invalid("Expected a JSON object.")
            return data

        def do_POST(self):
            if (
                not self.local_request()
                or self.headers.get("X-RoomAgent") != "local-v1"
                or self.headers.get_content_type() != "application/json"
            ):
                return self.send({"error": "Request not authorised."}, status=403)
            try:
                path = urlsplit(self.path).path
                if not path.startswith("/api/"):
                    return self.send({"error": "Not found."}, status=404)
                action = path.removeprefix("/api/")
                data = self.read_json()
                if action == "extract":
                    if not model:
                        raise Invalid("Local AI is off. Start with --ollama-model NAME.")
                    # Optional inference never edits the workspace or holds its lock.
                    return self.send({"rows": ai_extract(data.get("alert"), model)})
                with store.lock:
                    message = store.apply(action, data, self.headers.get("X-Workspace-Revision"))
                    result = json.dumps({"message": message, "state": store.snapshot(model)}).encode()
                self.send(result)
            except Changed as exc:
                self.send({"error": str(exc)}, status=409)
            except (ValueError, TypeError, OverflowError) as exc:
                self.send({"error": str(exc)}, status=400)
            except OSError:
                self.send({"error": "Could not save. Check folder permissions and free space."}, status=500)

        def log_message(self, *args):
            # Avoid logging listing identifiers and calendar downloads.
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="local port (0 chooses a free port)")
    parser.add_argument("--ollama-model", help="enable optional alert extraction with a local model")
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "workspace.json",
                        help="workspace JSON file, created on the first change")
    parser.add_argument("--open", action="store_true", help="open the local address in your browser")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port between 0 and 65535.")
    try:
        store = Store(args.data)
    except (OSError, Invalid) as exc:
        parser.error(str(exc))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(store, args.ollama_model))
    except OSError as exc:
        parser.error(f"Could not start on port {args.port}. Try --port 0. {exc}")
    with server:
        address = f"http://127.0.0.1:{server.server_port}/"
        print(f"RoomAgent is running at {address}\nKeep this window open. Press Ctrl+C to stop.", flush=True)
        if args.open:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
