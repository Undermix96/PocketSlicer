"""Fake Moonraker for end-to-end tests (stdlib only). Invented, not a real printer.

Implements POST /server/files/upload as documented (docs/research/2026-11-30-p2-stack.md §2),
checks the X-Api-Key header and the SHA-256 checksum, and records every upload.
Test-only endpoints: GET /_received (uploads so far), POST /_reset.
"""

from __future__ import annotations

import hashlib
import json
import os
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

RECEIVED: list[dict[str, Any]] = []
API_KEY = os.environ.get("REQUIRE_KEY", "")


def parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], bytes, str]:
    message = BytesParser(policy=HTTP).parsebytes(
        b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body
    )
    fields: dict[str, str] = {}
    data, filename = b"", ""
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        raw = part.get_payload(decode=True)
        payload = raw if isinstance(raw, bytes) else b""
        if name == "file":
            data, filename = payload, part.get_filename() or ""
        elif isinstance(name, str):
            fields[name] = payload.decode()
    return fields, data, filename


class Handler(BaseHTTPRequestHandler):
    def _json(self, status: int, body: Any) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/_received":
            self._json(200, RECEIVED)
        elif self.path == "/server/info":
            self._json(200, {"result": {"klippy_state": "ready"}})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        if self.path == "/_reset":
            RECEIVED.clear()
            self._json(200, {})
            return
        if self.path != "/server/files/upload":
            self._json(404, {"error": "not found"})
            return
        if API_KEY and self.headers.get("X-Api-Key") != API_KEY:
            self._json(401, {"error": "unauthorized"})
            return
        fields, data, filename = parse_multipart(self.headers.get("Content-Type", ""), body)
        digest = hashlib.sha256(data).hexdigest()
        if fields.get("checksum") and fields["checksum"] != digest:
            self._json(422, {"error": "checksum mismatch"})
            return
        start = fields.get("print") == "true"
        RECEIVED.append(
            {"filename": filename, "fields": fields, "sha256": digest, "size": len(data)}
        )
        path = "/".join(p for p in (fields.get("path"), filename) if p)
        self._json(
            201,
            {
                "item": {"path": path, "root": fields.get("root", "gcodes"), "size": len(data)},
                "print_started": start,
                "print_queued": False,
                "action": "create_file",
            },
        )

    def log_message(self, format: str, *args: Any) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 7125), Handler).serve_forever()  # noqa: S104
