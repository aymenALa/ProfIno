"""Pinned loopback-only AnythingLLM-compatible mock for contract verification."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any


MOCK_VERSION = "1.0.0"


class _Handler(BaseHTTPRequestHandler):
    server_version = "ProfInoAnythingLLMCompat/1.0.0"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_POST(self) -> None:
        expected_prefix = "/api/v1/workspace/"
        if not self.path.startswith(expected_prefix) or not self.path.endswith("/chat"):
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        workspace_slug = self.path[len(expected_prefix):-len("/chat")].strip("/")
        self.server.safe_request_metadata = {
            "method": self.command,
            "path": self.path,
            "workspace_slug": workspace_slug,
            "body_keys": sorted(body),
            "message_length": len(body.get("message", "")),
            "authorization_present": bool(self.headers.get("Authorization")),
            "status_code": self.server.response_status,
        }
        response = self.server.response_body
        encoded = json.dumps(response).encode("utf-8")
        self.send_response(self.server.response_status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


class LocalAnythingLLMCompatibleServer:
    """A disposable 127.0.0.1 server; never binds a non-loopback interface."""

    def __init__(self, response_body: dict[str, Any] | None = None, *, response_status: int = 200) -> None:
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._server.response_body = response_body or {
            "type": "textResponse",
            "version": "1",
            "textResponse": "A bounded local compatibility answer.",
            "sources": [{"filename": "Study Notes", "page": 1}],
        }
        self._server.response_status = response_status
        self._thread: Thread | None = None

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}"

    @property
    def safe_request_metadata(self) -> dict[str, Any] | None:
        return getattr(self._server, "safe_request_metadata", None)

    def __enter__(self) -> "LocalAnythingLLMCompatibleServer":
        self._thread = Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
