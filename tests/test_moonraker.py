"""Moonraker adapter against a fake transport that follows the documented API."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
import pytest

from pocketslicer.adapters.moonraker import Moonraker, classify_status
from pocketslicer.ports import SendError

GCODE = b"; invented\nG1 X1 Y1\n"


class Recorder:
    def __init__(self, status: int = 201, body: dict[str, object] | None = None) -> None:
        self.status = status
        self.body = body if body is not None else {"print_started": False}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, json=self.body)


def _gcode(tmp_path: Path) -> Path:
    p = tmp_path / "out.gcode"
    p.write_bytes(GCODE)
    return p


def _form(request: httpx.Request) -> bytes:
    request.read()
    return request.content


async def test_upload_fields_and_header(tmp_path: Path) -> None:
    rec = Recorder(body={"print_started": True})
    printer = Moonraker(
        "http://printer.example.lan:7125",
        api_key="invented-key",
        upload_path="pocketslicer",
        transport=httpx.MockTransport(rec),
    )
    outcome = await printer.upload(_gcode(tmp_path), "cube_01234567.gcode", start_print=True)
    assert outcome.ok and outcome.print_started
    (req,) = rec.requests
    assert req.method == "POST" and req.url.path == "/server/files/upload"
    assert req.headers["X-Api-Key"] == "invented-key"
    body = _form(req)
    for part in (
        b'name="root"\r\n\r\ngcodes',
        b'name="print"\r\n\r\ntrue',
        b'name="path"\r\n\r\npocketslicer',
        b'name="checksum"\r\n\r\n' + hashlib.sha256(GCODE).hexdigest().encode(),
        b'name="file"; filename="cube_01234567.gcode"',
        GCODE,
    ):
        assert part in body


async def test_no_key_no_path_print_false(tmp_path: Path) -> None:
    rec = Recorder()
    printer = Moonraker("http://p.example.lan", transport=httpx.MockTransport(rec))
    outcome = await printer.upload(_gcode(tmp_path), "x.gcode", start_print=False)
    assert outcome.ok and not outcome.print_started
    (req,) = rec.requests
    assert "X-Api-Key" not in req.headers
    body = _form(req)
    assert b'name="print"\r\n\r\nfalse' in body and b'name="path"' not in body


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (200, None),
        (201, None),
        (401, SendError.AUTH_FAILED),
        (403, SendError.AUTH_FAILED),
        (422, SendError.CHECKSUM_MISMATCH),
        (400, SendError.REJECTED),
        (404, SendError.REJECTED),
        (500, SendError.SERVER_ERROR),
        (503, SendError.SERVER_ERROR),
    ],
)
async def test_status_mapping(tmp_path: Path, status: int, expected: SendError | None) -> None:
    assert classify_status(status) == expected
    printer = Moonraker("http://p.example.lan", transport=httpx.MockTransport(Recorder(status)))
    outcome = await printer.upload(_gcode(tmp_path), "x.gcode", start_print=False)
    assert outcome.error == expected


async def test_unreachable(tmp_path: Path) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    printer = Moonraker("http://p.example.lan", transport=httpx.MockTransport(fail))
    outcome = await printer.upload(_gcode(tmp_path), "x.gcode", start_print=True)
    assert outcome.error is SendError.UNREACHABLE


async def test_non_json_success_body(tmp_path: Path) -> None:
    def ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, text="created")

    printer = Moonraker("http://p.example.lan", transport=httpx.MockTransport(ok))
    outcome = await printer.upload(_gcode(tmp_path), "x.gcode", start_print=True)
    assert outcome.ok and not outcome.print_started
