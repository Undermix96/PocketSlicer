"""Entry point: reads the environment (D16), wires the adapters and starts the server."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from pocketslicer.adapters.moonraker import Moonraker
from pocketslicer.adapters.prusaslicer_cli import PrusaSlicerCli
from pocketslicer.api import create_app
from pocketslicer.config import Settings, load_settings
from pocketslicer.store import JobStore

FRONTEND_DIR = Path(os.environ.get("FRONTEND_DIR", "/app/frontend"))


def build(settings: Settings) -> FastAPI:
    engine = PrusaSlicerCli(timeout_s=settings.slice_timeout_s, threads=settings.slice_threads)
    printer = (
        Moonraker(
            settings.moonraker_url,
            api_key=settings.moonraker_api_key,
            upload_path=settings.moonraker_upload_path,
        )
        if settings.moonraker_url
        else None
    )
    return create_app(settings, engine, printer, JobStore(settings.data_dir), FRONTEND_DIR)


def main() -> None:
    settings = load_settings(os.environ)
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx logs every request URL at INFO; keep it quiet so no address detail reaches the log.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # Bound inside the container; every API call needs the single user's session (D52). Over plain
    # HTTP the session travels unencrypted: use HTTPS through a reverse proxy (D53).
    uvicorn.run(
        build(settings),
        host="0.0.0.0",  # noqa: S104
        port=settings.port,
        log_level=settings.log_level,
        access_log=False,
    )


def healthcheck() -> None:
    """Container healthcheck: uses the validated PORT, like the server does."""
    import sys
    import urllib.request

    port = load_settings(os.environ).port
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=4):
            pass
    except OSError:
        sys.exit(1)


if __name__ == "__main__":
    main()
