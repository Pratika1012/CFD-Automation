"""Local HTTP API and static browser frontend, with no package dependencies."""

from __future__ import annotations

import json
import mimetypes
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import execution, operations, views
from .storage import audit, connect, initialize, seed
from .validation import ACTORS, RequestError

CREATE_ACTIONS = {
    "orders": execution.order,
    "scenarios": execution.scenario,
    "controls": execution.control,
    "payments": operations.payment,
    "kyc": operations.create_kyc,
    "tickets": operations.create_ticket,
    "coach": operations.coach,
    "approvals": operations.create_approval,
}
REVIEW_ACTIONS = {
    "kyc": operations.review_kyc,
    "tickets": operations.review_ticket,
    "approvals": operations.decide_approval,
}
EXPORTS = {
    "/api/export/audit.csv": ("audit", "audit.csv", "text/csv; charset=utf-8"),
    "/api/export/orders.csv": ("orders", "orders.csv", "text/csv; charset=utf-8"),
    "/api/export/brief.md": ("brief", "weekly-executive-brief.md", "text/markdown; charset=utf-8"),
}
FRONTEND_TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript"}
MAX_REQUEST_SIZE = 16_384


def handler_for(db_path: Path, static_dir: Path):
    class DemoHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.read_request()

        def do_HEAD(self):
            self.read_request()

        def do_POST(self):
            try:
                parts = self.route_path().strip("/").split("/")
                if len(parts) not in {2, 3} or parts[0] != "api":
                    raise RequestError("Endpoint not found.", 404)
                collection = parts[1]
                actor = self.headers.get("X-Demo-Actor", "operator").strip().lower()
                if actor not in ACTORS:
                    raise RequestError("Choose a valid demo role.", 403)
                if len(parts) == 2 and collection == "reset":
                    data = self.json_body()
                    if data:
                        raise RequestError("Reset accepts an empty JSON object.")
                    with connect(db_path, write=True) as database:
                        seed(database)
                        audit(database, "System", "Demo reset", ACTORS[actor], "Workspace", "Synthetic fixtures restored.")
                    self.send_json(200, {"message": "The workspace was reset to the seeded demonstration."})
                elif len(parts) == 2 and collection in CREATE_ACTIONS:
                    data = self.json_body()
                    with connect(db_path, write=True) as database:
                        result = CREATE_ACTIONS[collection](database, data, actor)
                    self.send_json(201 if "id" in result else 200, result)
                elif len(parts) == 3 and collection in REVIEW_ACTIONS:
                    data = self.json_body()
                    with connect(db_path, write=True) as database:
                        result = REVIEW_ACTIONS[collection](database, parts[2], data, actor)
                    self.send_json(200, result)
                else:
                    raise RequestError("Endpoint not found.", 404)
            except RequestError as error:
                self.send_json(error.status, {"error": str(error)})
            except sqlite3.Error as error:
                self.log_error("SQLite request failed: %s", error)
                self.send_json(503, {"error": "The demo database is temporarily unavailable. Retry the action."})
            except (BrokenPipeError, ConnectionResetError):
                pass

        def read_request(self):
            try:
                path = self.route_path()
                if path == "/api/state":
                    with connect(db_path) as database:
                        data = views.snapshot(database)
                    self.send_json(200, data)
                    return
                if path in EXPORTS:
                    export, filename, content_type = EXPORTS[path]
                    with connect(db_path) as database:
                        contents = views.export_brief(database) if export == "brief" else views.export_csv(database, export)
                    self.send_bytes(200, contents.encode("utf-8"), content_type, filename=filename)
                    return
                if path.startswith("/api/"):
                    raise RequestError("Endpoint not found.", 404)
                self.send_static(path)
            except RequestError as error:
                self.send_json(error.status, {"error": str(error)})
            except sqlite3.Error as error:
                self.log_error("SQLite snapshot failed: %s", error)
                self.send_json(503, {"error": "The demo database is temporarily unavailable. Retry the action."})
            except (BrokenPipeError, ConnectionResetError):
                pass

        def route_path(self) -> str:
            try:
                return unquote(urlsplit(self.path).path, errors="strict")
            except (ValueError, UnicodeError):
                raise RequestError("The request path is invalid.") from None

        def json_body(self) -> dict:
            if self.headers.get_content_type() != "application/json":
                raise RequestError("Use an application/json request body.", 415)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise RequestError("Invalid request length.") from None
            if length > MAX_REQUEST_SIZE:
                raise RequestError("The demo request is too large.", 413)
            if length <= 0:
                raise RequestError("Send a nonempty JSON object.")
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, RecursionError):
                raise RequestError("The request body is not valid JSON.") from None
            if not isinstance(payload, dict):
                raise RequestError("The request body must be a JSON object.")
            return payload

        def send_static(self, path: str):
            if "\x00" in path or "\\" in path:
                raise RequestError("File not found.", 404)
            requested = (static_dir / (path.lstrip("/") or "index.html")).resolve()
            if not requested.is_relative_to(static_dir) or not requested.is_file():
                raise RequestError("File not found.", 404)
            content_type = FRONTEND_TYPES.get(requested.suffix.lower())
            if content_type is None:
                content_type = mimetypes.guess_type(requested.name)[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
                content_type += "; charset=utf-8"
            self.send_bytes(200, requested.read_bytes(), content_type)

        def send_json(self, status: int, data: dict):
            self.send_bytes(status, json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                            "application/json; charset=utf-8")

        def send_bytes(self, status: int, payload: bytes, content_type: str, *, filename: str | None = None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

    return DemoHandler


def make_server(host: str, port: int, db_path: Path, static_dir: Path) -> ThreadingHTTPServer:
    db_path = Path(db_path).resolve()
    static_dir = Path(static_dir).resolve()
    initialize(db_path)
    return ThreadingHTTPServer((host, port), handler_for(db_path, static_dir))


def serve(host: str, port: int, db_path: Path, static_dir: Path) -> None:
    with make_server(host, port, db_path, static_dir) as server:
        address, actual_port = server.server_address
        print(f"Brokerage demo running at http://{address}:{actual_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nBrokerage demo stopped.", flush=True)
