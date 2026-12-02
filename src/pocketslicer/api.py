"""REST API and static frontend (D2: frontend and backend talk only over this API).

Errors are always JSON `{"error": "<code>"}` with stable codes; the UI translates them (D18).
Unexpected exceptions are caught here and logged by type only: their messages can contain user
file names. Every call except the healthcheck and the session endpoints needs the session of
the single user (D52); the middleware also refuses cross-origin writes and adds the security
headers (D55).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, StrictStr
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from pocketslicer import SOURCE_URL, __version__
from pocketslicer.config import Settings
from pocketslicer.domain.auth import SESSION_LIFETIME, LoginLock, Sessions, credentials_match
from pocketslicer.domain.jobs import Job, JobState
from pocketslicer.domain.names import unique_model_names
from pocketslicer.domain.options import OptionSchema
from pocketslicer.domain.plate import PLATE_KEYS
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
from pocketslicer.plates import ensure_mesh, ensure_preview, upload_within_limits
from pocketslicer.ports import PrinterHost, SendError, SlicerEngine
from pocketslicer.profiles import ProfileLibrary, ProfileScan
from pocketslicer.security import (
    SAFE_METHODS,
    SECURITY_HEADERS,
    SESSION_COOKIE,
    came_over_https,
    host_allowed,
    is_cross_origin,
)
from pocketslicer.store import JobStore
from pocketslicer.worker import SliceWorker

log = logging.getLogger(__name__)

_CHUNK = 1 << 20
CLEANUP_INTERVAL_S = 600
# Multipart overhead allowed on top of MAX_UPLOAD_MB (boundaries, headers, the profile field).
_MULTIPART_SLACK = 1 << 20
# D55: every other request body is small JSON.
_MAX_JSON_BYTES = 1 << 20
# Reachable without a session (D52).
_OPEN_PATHS = frozenset({"/api/health", "/api/session"})
_STATUS_CODES = {
    400: "invalid_request",
    404: "not_found",
    405: "method_not_allowed",
    411: "invalid_request",
    413: "upload_too_large",
}


class FrontendFiles(StaticFiles):
    """The built web app. Files under `assets/` carry a hash in their name and never change;
    everything else is checked on each use, so a new release is picked up at once (D45)."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            hashed = path.replace("\\", "/").startswith("assets/")
            response.headers["cache-control"] = (
                "public, max-age=31536000, immutable" if hashed else "no-cache"
            )
            if path.endswith(".webmanifest"):
                response.headers["content-type"] = "application/manifest+json"
        return response


def error(
    status: int, code: str, parameter: str | None = None, *, no_store: bool = False
) -> JSONResponse:
    content = {"error": code}
    if parameter is not None:
        # The parameter key (not display text) so the UI can point at the field (D18).
        content["parameter"] = parameter
    response = JSONResponse(status_code=status, content=content)
    if no_store:  # answers that do not pass through the middleware's header step
        response.headers["Cache-Control"] = "no-store"
    return response


def selected_presets(scan: ProfileScan, ids: dict[PresetType, str]) -> list[Preset] | None:
    """The selected presets in merge order (D22); None if any id is unknown for its type."""
    found = [scan.get(ids[t], t) for t in MERGE_ORDER]
    return None if any(p is None for p in found) else [p for p in found if p is not None]


class ConfigRequest(BaseModel):
    """New settings for an uploaded job (D27): the same fields as the upload form."""

    printer: str
    filament: str
    print: str
    overrides: dict[str, Any] = {}


@dataclass(frozen=True)
class JobSettings:
    presets: dict[str, str]  # preset type -> preset name
    overrides: dict[str, str]
    config_text: str
    plate_settings: dict[str, str]


class LoginRequest(BaseModel):
    username: StrictStr = Field(max_length=1024)
    password: StrictStr = Field(max_length=4096)


class SendRequest(BaseModel):
    # Strict: only JSON true starts a print, never "yes", "1" or 1.
    print: StrictBool = False


def job_view(job: Job, store: JobStore) -> dict[str, Any]:
    view: dict[str, Any] = {
        "id": job.id,
        "state": job.state.value,
        # The models are converted: settings can change without a new upload (D27).
        "prepared": job.prepared,
        "error": job.error.value if job.error else None,
        "error_detail": job.error_detail,
        "plate_error": job.plate_error,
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
    data_limit = settings.max_data_mb * 1024 * 1024
    runtime_warnings: list[str] = []
    sessions = Sessions()
    login_lock = LoginLock()

    async def storage_full() -> bool:
        """The job data is at MAX_DATA_MB (D55): new uploads and slices wait for retention."""
        try:
            return await asyncio.to_thread(store.usage_bytes) >= data_limit
        except OSError:
            return False  # a failed count must not block the app; writes report their own errors

    async def cleanup_loop() -> None:
        while True:
            try:
                store.cleanup(settings.retention_hours)
                store.sweep_stale_views()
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

    def refused(request: Request) -> JSONResponse | None:
        """The checks before any handler (D52, D55), in order; None lets the request through."""
        path = request.url.path
        headers = request.headers
        if path != "/api/health" and not host_allowed(headers, settings.allowed_hosts):
            return error(400, "host_not_allowed")
        if not path.startswith("/api/"):
            return None  # the web app itself holds no data
        if request.method not in SAFE_METHODS and is_cross_origin(headers):
            return error(403, "cross_origin")
        if path not in _OPEN_PATHS:
            if not settings.auth_configured:
                return error(503, "auth_not_configured")
            if not sessions.valid(request.cookies.get(SESSION_COOKIE), store.now()):
                return error(401, "auth_required")
        if request.method in ("POST", "PUT", "PATCH"):
            limit = upload_limit + _MULTIPART_SLACK if path == "/api/jobs" else _MAX_JSON_BYTES
            length = headers.get("content-length")
            if length is None and "transfer-encoding" not in headers:
                length = "0"  # no body at all (e.g. a bare POST to /slice)
            if length is None or not length.isdigit():
                return error(411, "invalid_request")
            if int(length) > limit:
                code = "upload_too_large" if path == "/api/jobs" else "request_too_large"
                return error(413, code)
        return None

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response: Response | None = refused(request)
        if response is None:
            try:
                response = await call_next(request)
            except Exception as exc:
                # Only the type: messages may contain user file names (logs hold no personal data).
                log.error("unhandled error: %s", type(exc).__name__)
                response = error(500, "internal_error")
        if request.url.path.startswith("/api/"):
            # Answers about a job are never reused by a cache between the app and the user.
            response.headers.setdefault("Cache-Control", "no-store")
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, __: RequestValidationError) -> JSONResponse:
        return error(400, "invalid_request")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return error(exc.status_code, _STATUS_CODES.get(exc.status_code, "invalid_request"))

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    def session_state(request: Request) -> dict[str, Any]:
        if not settings.auth_configured:
            # Only the problem codes, so the page can say which variable to set (D52).
            problems = [w for w in settings.warnings if w.startswith("auth_")]
            return {"state": "blocked", "problems": problems}
        logged_in = sessions.valid(request.cookies.get(SESSION_COOKIE), store.now())
        return {"state": "ok" if logged_in else "login"}

    @app.get("/api/session")
    async def get_session(request: Request) -> dict[str, Any]:
        return session_state(request)

    @app.post("/api/session", response_model=None)
    async def login(request: Request, body: LoginRequest) -> dict[str, Any] | JSONResponse:
        if settings.auth_username is None or settings.auth_password is None:
            return error(503, "auth_not_configured")
        now = store.now()
        wait = login_lock.remaining(now)
        if wait > timedelta(0):
            seconds = max(1, math.ceil(wait.total_seconds()))
            locked = error(429, "login_locked")
            locked.headers["Retry-After"] = str(seconds)
            return locked
        if not credentials_match(
            settings.auth_username, settings.auth_password, body.username, body.password
        ):
            login_lock.failed(now)
            log.info("login failed")  # never the typed values (logs hold no personal data)
            return error(401, "login_failed")
        login_lock.succeeded()
        sessions.end(request.cookies.get(SESSION_COOKIE))
        token = sessions.create(now)
        log.info("login succeeded")
        response = JSONResponse({"state": "ok"})
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=int(SESSION_LIFETIME.total_seconds()),
            path="/",
            secure=came_over_https(request.url.scheme, request.headers),
            httponly=True,
            samesite="strict",
        )
        return response

    @app.delete("/api/session")
    async def logout(request: Request) -> JSONResponse:
        sessions.end(request.cookies.get(SESSION_COOKIE))
        response = JSONResponse({"state": "login"})
        response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict")
        return response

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

    async def job_settings(
        printer: str, filament: str, print: str, overrides: Any
    ) -> JobSettings | JSONResponse:
        """Validated presets and overrides as a job config (D22-D25), or the error response."""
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
            checked = validate_overrides(overrides, base.keys(), option_schema)
        except OverrideRejectedError as exc:
            return error(400, exc.code.value, exc.key)
        values = job_config(base, checked)
        try:
            # Overrides last (D22), fixed values after them (D25); render_ini re-checks every line.
            config_text = render_ini(values)
        except ValueError:
            # A preset value that cannot be written safely (for example a line separator).
            return error(400, "preset_invalid")
        return JobSettings(
            {p.type.value: p.name for p in chosen},
            checked,
            config_text,
            {k: values[k] for k in PLATE_KEYS if k in values},
        )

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
        try:
            parsed = json.loads(overrides)
        except ValueError, RecursionError:  # JSONDecodeError, or an int over the digit limit
            return error(400, OverrideError.INVALID.value)
        chosen_settings = await job_settings(printer, filament, print, parsed)
        if isinstance(chosen_settings, JSONResponse):
            return chosen_settings
        uploads = [f for f in files if f.filename]
        if not uploads:
            return error(400, "no_files")
        if len(uploads) > settings.max_files:
            return error(400, "too_many_files")
        if worker.pending >= settings.max_queued_jobs:
            return error(429, "queue_full")
        if await storage_full():
            return error(507, "storage_full")
        try:
            model_names = unique_model_names(f.filename or "" for f in uploads)
        except ValueError:
            return error(400, "unsupported_file_type")
        try:
            job = store.create(
                chosen_settings.presets,
                chosen_settings.overrides,
                model_names,
                chosen_settings.config_text,
                chosen_settings.plate_settings,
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
        if failure is None:
            for name in model_names:
                path = store.models_dir(job.id) / name
                if name.lower().endswith(".3mf") and not await asyncio.to_thread(
                    upload_within_limits, path
                ):
                    failure = error(400, "model_too_complex")
                    break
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
            "job created: models=%d bytes=%d overrides=%d",
            len(model_names),
            total,
            len(chosen_settings.overrides),
        )
        return {"id": job.id}

    @app.get("/api/jobs/{job_id}", response_model=None)
    async def get_job(job_id: str) -> dict[str, Any] | JSONResponse:
        job = store.get(job_id)
        if job is None:
            return error(404, "job_not_found")
        return job_view(job, store)

    @app.put("/api/jobs/{job_id}/config", status_code=202, response_model=None)
    async def change_config(job_id: str, request: ConfigRequest) -> dict[str, Any] | JSONResponse:
        """New settings: arrange again without re-uploading (D27); drops a previous slice."""
        job = store.get(job_id)
        if job is None:
            return error(404, "job_not_found")
        if job.is_busy:
            return error(409, "job_busy")
        if not job.prepared:
            return error(409, "job_not_ready")
        new_settings = await job_settings(
            request.printer, request.filament, request.print, request.overrides
        )
        if isinstance(new_settings, JSONResponse):
            return new_settings
        if store.get(job_id) is not job:  # removed (retention) while the presets were read
            return error(404, "job_not_found")
        if job.is_busy:  # changed while the presets were read
            return error(409, "job_busy")
        if worker.pending >= settings.max_queued_jobs:
            return error(429, "queue_full")
        try:
            store.update_config(
                job,
                new_settings.presets,
                new_settings.overrides,
                new_settings.config_text,
                new_settings.plate_settings,
            )
        except OSError as exc:
            log.error("cannot write job config: %s", type(exc).__name__)
            return error(507, "storage_error")
        job.rearrange(store.now())
        worker.submit(job.id)
        return job_view(job, store)

    @app.post("/api/jobs/{job_id}/slice", status_code=202, response_model=None)
    async def slice_job(job_id: str) -> dict[str, Any] | JSONResponse:
        job = store.get(job_id)
        if job is None:
            return error(404, "job_not_found")
        if not job.sliceable:
            return error(409, "job_not_ready")
        if await storage_full():
            return error(507, "storage_full")
        if store.get(job_id) is not job or not job.sliceable:  # changed while the disk was read
            return error(409, "job_not_ready")
        if worker.pending >= settings.max_queued_jobs:
            return error(429, "queue_full")
        job.queue(store.now())
        worker.submit(job.id)
        return job_view(job, store)

    @app.get("/api/jobs/{job_id}/plate", response_model=None)
    async def plate_mesh(job_id: str) -> FileResponse | JSONResponse:
        """The arranged parts as the binary viewer mesh (D28)."""
        job = store.get(job_id)
        if job is None:
            return error(404, "job_not_found")
        if not job.prepared or job.state is JobState.PREPARING or job.plate_error is not None:
            return error(409, "job_not_ready")
        mesh = store.mesh(job_id)
        try:
            ok = await asyncio.to_thread(ensure_mesh, store.plate(job_id), mesh)
        except OSError as exc:
            log.error("cannot build the plate mesh: %s", type(exc).__name__)
            return error(507, "storage_error")
        if not ok:
            return error(410, "plate_missing")
        return FileResponse(mesh, media_type="application/octet-stream")

    @app.get("/api/jobs/{job_id}/preview", response_model=None)
    async def preview(job_id: str) -> FileResponse | JSONResponse:
        """The G-code preview for the layer viewer (D28), built on first request and cached."""
        path = finished_output(job_id)
        if isinstance(path, JSONResponse):
            return path
        target = store.preview(job_id)
        try:
            ok = await asyncio.to_thread(ensure_preview, path, target)
        except OSError as exc:
            log.error("cannot build the G-code preview: %s", type(exc).__name__)
            return error(507, "storage_error")
        if not ok:
            return error(410, "gcode_missing")
        return FileResponse(target, media_type="application/octet-stream")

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
        app.mount("/", FrontendFiles(directory=frontend_dir, html=True), name="frontend")
    return app
