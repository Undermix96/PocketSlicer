"""PrinterHost adapter for Moonraker (Klipper).

API checked on 2026-11-30 (docs/research/2026-11-30-p2-stack.md §2):
POST /server/files/upload, multipart `file`, fields `root`, `path`, `checksum`, `print`;
201 on success; 422 on checksum mismatch; API key in the `X-Api-Key` header.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import httpx

from pocketslicer.ports import SendError, UploadOutcome

log = logging.getLogger(__name__)

_CHUNK = 1 << 20


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def classify_status(status: int) -> SendError | None:
    if status in (200, 201):
        return None
    if status in (401, 403):
        return SendError.AUTH_FAILED
    if status == 422:
        return SendError.CHECKSUM_MISMATCH
    if 400 <= status < 500:
        return SendError.REJECTED
    return SendError.SERVER_ERROR


class Moonraker:
    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        upload_path: str | None = None,
        timeout_s: float = 60,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._headers = {"X-Api-Key": api_key} if api_key else {}
        self._upload_path = upload_path
        self._timeout = httpx.Timeout(timeout_s, connect=10)
        self._transport = transport

    async def upload(self, gcode: Path, remote_name: str, start_print: bool) -> UploadOutcome:
        data = {
            "root": "gcodes",
            "print": "true" if start_print else "false",
            "checksum": sha256_of(gcode),
        }
        if self._upload_path:
            data["path"] = self._upload_path
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                headers=self._headers,
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                with gcode.open("rb") as fh:
                    response = await client.post(
                        "/server/files/upload",
                        data=data,
                        files={"file": (remote_name, fh, "application/octet-stream")},
                    )
        except httpx.TransportError as exc:
            log.warning("moonraker unreachable: %s", type(exc).__name__)
            return UploadOutcome(error=SendError.UNREACHABLE)
        error = classify_status(response.status_code)
        if error is not None:
            log.warning("moonraker upload failed: status=%d", response.status_code)
            return UploadOutcome(error=error)
        print_started = False
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            print_started = bool(body.get("print_started", False))
        log.info("moonraker upload ok: print=%s started=%s", start_print, print_started)
        return UploadOutcome(error=None, print_started=print_started)
