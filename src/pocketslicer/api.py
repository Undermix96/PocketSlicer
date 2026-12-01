"""REST API and static frontend (D2: frontend and backend talk only over this API).

Errors are always JSON `{"error": "<code>"}` with stable codes; the UI translates them (D18).
Unexpected exceptions are caught here and logged by type only: their messages can contain user
file names. No authentication until P6 (D10): run only on a LAN or behind a VPN.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictBool
from starlette.exceptions import HTTPException as StarletteHTTPException

from pocketslicer import SOURCE_URL, __version__
from pocketslicer.config import Settings
from pocketslicer.domain.jobs import Job, JobState
from pocketslicer.domain.names import unique_model_names
from pocketslicer.domain.options import OptionSchema
from pocketslicer.domain.presets import (
    MERGE_ORDER,
    OverrideError,
    OverrideRejectedError,
    Preset,
    PresetType,
    job_config,
    merge,
    render_ini,
    validate_overrides,
)
from pocketslicer.option_schema import load_schema
from pocketslicer.ports import PrinterHost, SendError, SlicerEngine
from pocketslicer.profiles import ProfileLibrary, ProfileScan
from pocketslicer.store import JobStore
from pocketslicer.worker import SliceWorker

log = logging.getLogger(__name__)

_CHUNK = 1 << 20
CLEANUP_INTERVAL_S = 600
# Multipart overhead allowed on top of MAX_UPLOAD_MB (boundaries, headers, the profile field).
_MULTIPART_SLACK = 1 << 20
_STATUS_CODES = {
    400: "invalid_request",
    404: "not_found",
    405: "method_not_allowed",
    411: "invalid_request",
    413: "upload_too_large",
}


def error(status: int, code: str, parameter: str | None = None) -> JSONResponse:
    content = {"error": code}
    if parameter is not None:
        # The parameter key (not display text) so the UI can point at the field (D18).
        content["parameter"] = parameter
    return JSONResponse(status_code=status, content=content)


def selected_presets(scan: ProfileScan, ids: dict[PresetType, str]) -> list[Preset] | None:
    """The selected presets in merge order (D22); None if any id is unknown for its type."""
    found = [scan.get(ids[t], t) for t in MERGE_ORDER]
    return None if any(p is None for p in found) else [p for p in found if p is not None]


class SendRequest(BaseModel):
    # Strict: only JSON true starts a print, never "yes", "1" or 1.
    print: StrictBool = False


def job_view(job: Job, store: JobStore) -> dict[str, Any]:
    view: dict[str, Any] = {
        "id": job.id,
        "state": job.state.value,
        "error": job.error.value if job.error else None,
        "error_detail": job.error_detail,
        "presets": job.presets,
        "overrides": job.overrides,
        "models": job.models,
        "gcode_name": job.gcode_name,
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "stats": None,
    }
    if job.state is JobState.DONE:
        view["stats"] = asdict(store.stats(job.id))
    return view


def create_app(
    settings: Settings,
    engine: SlicerEngine,
    printer: PrinterHost | None,
    store: JobStore,
    frontend_dir: Path | None = None,
    schema: OptionSchema | None = None,
) -> FastAPI:
    worker = SliceWorker(store, engine)
    library = ProfileLibrary(settings.profiles_dir)
    option_schema = schema if schema is not None else load_schema()
    upload_limit = settings.max_upload_mb * 1024 * 1024
    runtime_warnings: list[str] = []

    async def cleanup_loop() -> None:
        while True:
            try:
                store.cleanup(settings.retention_hours)
            except OSError as exc:
                log.error("retention cleanup failed: %s", type(exc).__name__)
            await asyncio.sleep(CLEANUP_INTERVAL_S)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            store.reset_disk()
        except OSError as exc:
            # D16: never crash on configuration problems; jobs are refused with a clear code.
            log.error("data folder not writable: %s", type(exc).__name__)
            runtime_warnings.append("data_dir_unwritable")
        for warning in (*settings.warnings, *runtime_warnings):
            log.warning("configuration: %s", warning)
        worker.start()
        cleaner = asyncio.create_task(cleanup_loop())
        try:
            yield
        finally:
            cleaner.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await cleaner
            await worker.stop()

    app = FastAPI(
        title="PocketSlicer",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.worker = worker

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method == "POST" and request.url.path == "/api/jobs":
            length = request.headers.get("content-length")
            if length is None or not length.isdigit():
                return error(411, "invalid_request")
            if int(length) > upload_limit + _MULTIPART_SLACK:
                return error(413, "upload_too_large")
        try:
            return await call_next(request)
        except Exception as exc:
            # Only the type: messages may contain user file names (logs hold no personal data).
            log.error("unhandled error: %s", type(exc).__name__)
            return error(500, "internal_error")

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, __: RequestValidationError) -> JSONResponse:
        return error(400, "invalid_request")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return error(exc.status_code, _STATUS_CODES.get(exc.status_code, "invalid_request"))

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/config")
    async def config() -> dict[str, Any]:
        warnings = [*settings.warnings, *runtime_warnings]
        scan = await asyncio.to_thread(library.scan)
        if scan is None:
            warnings.append("profiles_dir_unreadable")
        else:
            warnings.extend(scan.warnings)
        return {
            "version": __version__,
            "source_url": SOURCE_URL,
            "printer_configured": settings.printer_configured and printer is not None,
            "max_upload_mb": settings.max_upload_mb,
            "max_files": settings.max_files,
            "retention_hours": settings.retention_hours,
            "warnings": warnings,
        }

    @app.get("/api/profiles", response_model=None)
    async def profiles() -> dict[str, list[dict[str, str]]] | JSONResponse:
        scan = await asyncio.to_thread(library.scan)
        if scan is None:
            return error(503, "profiles_dir_unreadable")
        return {
            t.value: [{"id": p.id, "name": p.name} for p in scan.of_type(t)] for t in PresetType
        }

    @app.get("/api/profiles/values", response_model=None)
    async def profile_values(
        printer: Annotated[str, Query()],
        filament: Annotated[str, Query()],
        print: Annotated[str, Query()],
    ) -> dict[str, dict[str, str]] | JSONResponse:
        """Merged values of the selected presets, the defaults of the override fields."""
        scan = await asyncio.to_thread(library.scan)
        if scan is None:
            return error(503, "profiles_dir_unreadable")
        chosen = selected_presets(
            scan,
            {PresetType.PRINTER: printer, PresetType.FILAMENT: filament, PresetType.PRINT: print},
        )
        if chosen is None:
            return error(400, "unknown_preset")
        return {"values": merge(chosen[0].values, chosen[1].values, chosen[2].values)}

    @app.post("/api/jobs", status_code=202, response_model=None)
    async def create_job(
        printer: Annotated[str, Form()],
        filament: Annotated[str, Form()],
        print: Annotated[str, Form()],
        files: Annotated[list[UploadFile], File()],
        overrides: Annotated[str, Form()] = "{}",
    ) -> dict[str, str] | JSONResponse:
        if "data_dir_unwritable" in runtime_warnings:
            return error(503, "data_dir_unwritable")
        scan = await asyncio.to_thread(library.scan)
        if scan is None:
            return error(503, "profiles_dir_unreadable")
        chosen = selected_presets(
            scan,
            {PresetType.PRINTER: printer, PresetType.FILAMENT: filament, PresetType.PRINT: print},
        )
        if chosen is None:
            return error(400, "unknown_preset")
        base = merge(chosen[0].values, chosen[1].values, chosen[2].values)
        try:
            checked = validate_overrides(json.loads(overrides), base.keys(), option_schema)
        except ValueError, RecursionError:  # JSONDecodeError, or an int over the digit limit
            return error(400, OverrideError.INVALID.value)
        except OverrideRejectedError as exc:
            return error(400, exc.code.value, exc.key)
        try:
            # Overrides last (D22), fixed values after them (D25); render_ini re-checks every line.
            config_text = render_ini(job_config(base, checked))
        except ValueError:
            # A preset value that cannot be written safely (for example a line separator).
            return error(400, "preset_invalid")
        uploads = [f for f in files if f.filename]
        if not uploads:
            return error(400, "no_files")
        if len(uploads) > settings.max_files:
            return error(400, "too_many_files")
        if worker.pending >= settings.max_queued_jobs:
            return error(429, "queue_full")
        try:
            model_names = unique_model_names(f.filename or "" for f in uploads)
        except ValueError:
            return error(400, "unsupported_file_type")
        try:
            job = store.create(
                {p.type.value: p.name for p in chosen}, checked, model_names, config_text
            )
        except OSError as exc:
            log.error("cannot create job folder: %s", type(exc).__name__)
            return error(507, "storage_error")
        total = 0
        failure: JSONResponse | None = None
        try:
            for upload, name in zip(uploads, model_names, strict=True):
                with (store.models_dir(job.id) / name).open("wb") as out:
                    while chunk := await upload.read(_CHUNK):
                        total += len(chunk)
                        if total > upload_limit:
                            failure = error(413, "upload_too_large")
                            break
                        out.write(chunk)
                if failure is not None:
                    break
        except OSError as exc:
            log.error("cannot store upload: %s", type(exc).__name__)
            failure = error(507, "storage_error")
        if failure is None and worker.pending >= settings.max_queued_jobs:
            # Checked again after the upload: concurrent requests may have filled the queue
            # meanwhile. No await between this check and submit(), so it cannot be overtaken.
            failure = error(429, "queue_full")
        if failure is not None:
            # Files are closed here: deleting an open file fails on some platforms.
            store.discard(job.id)
            return failure
        worker.submit(job.id)
        log.info(
            "job created: models=%d bytes=%d overrides=%d", len(model_names), total, len(checked)
        )
        return {"id": job.id}

    @app.get("/api/jobs/{job_id}", response_model=None)
    async def get_job(job_id: str) -> dict[str, Any] | JSONResponse:
        job = store.get(job_id)
        if job is None:
            return error(404, "job_not_found")
        return job_view(job, store)

    def finished_output(job_id: str) -> Path | JSONResponse:
        job = store.get(job_id)
        if job is None:
            return error(404, "job_not_found")
        if job.state is not JobState.DONE:
            return error(409, "job_not_done")
        path = store.output(job_id)
        if not path.is_file():
            return error(410, "gcode_missing")
        return path

    @app.get("/api/jobs/{job_id}/gcode", response_model=None)
    async def download(job_id: str) -> FileResponse | JSONResponse:
        path = finished_output(job_id)
        if isinstance(path, JSONResponse):
            return path
        job = store.get(job_id)
        name = job.gcode_name if job else "output.gcode"
        return FileResponse(path, media_type="text/x-gcode", filename=name)

    @app.post("/api/jobs/{job_id}/send", response_model=None)
    async def send(job_id: str, request: SendRequest) -> dict[str, Any] | JSONResponse:
        path = finished_output(job_id)
        if isinstance(path, JSONResponse):
            return path
        job = store.get(job_id)
        if job is None:
            return error(404, "job_not_found")
        if printer is None or not settings.printer_configured:
            return error(503, SendError.NOT_CONFIGURED.value)
        try:
            outcome = await printer.upload(path, job.gcode_name, request.print)
        except OSError as exc:
            log.error("cannot read G-code for sending: %s", type(exc).__name__)
            return error(410, "gcode_missing")
        if outcome.error is not None:
            return error(502, outcome.error.value)
        return {"ok": True, "print_started": outcome.print_started}

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def unknown_api(rest: str) -> JSONResponse:
        return error(404, "not_found")

    if frontend_dir is not None and frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
    return app
