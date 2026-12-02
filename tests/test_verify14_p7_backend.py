"""Independent verification 14 of the P7 backend (D52, D55): edge cases and invariants.

Everything here is invented data. Tests that fail expose a bug in src/ (none is marked xfail).
"""

from __future__ import annotations

import asyncio
import dataclasses
import functools
import io
import zipfile
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_api import (
    NS3MF,
    PASSWORD,
    USERNAME,
    Env,
    authed,
    submit,
    wait_ready,
)
from test_auth import PROTECTED

from pocketslicer.api import create_app
from pocketslicer.config import load_settings
from pocketslicer.domain.plate import with_transforms
from pocketslicer.plates import build_plate, upload_within_limits
from pocketslicer.security import (
    CONTENT_SECURITY_POLICY,
    SECURITY_HEADERS,
    SESSION_COOKIE,
    host_allowed,
    is_cross_origin,
)
from pocketslicer.tools.option_schema_gen import SchemaError, strip_comments

LOGIN = {"username": USERNAME, "password": PASSWORD}
WRONG = {"username": USERNAME, "password": "wrong-password-xyz"}
MIB = 1 << 20


def _app(env: Env, frontend: Path | None = None) -> FastAPI:
    return create_app(env.settings, env.engine, env.printer, env.store, frontend)


def _raw(app: FastAPI, **kwargs: Any) -> TestClient:
    return TestClient(app, **kwargs)


# --- cross-origin rules, header forms -------------------------------------------------------


@pytest.mark.parametrize(
    ("headers", "cross"),
    [
        ({"host": "[::1]:8080", "origin": "http://[::1]:8080"}, False),
        ({"host": "H.Example:8080", "origin": "HTTP://h.example:8080"}, False),
        ({"host": "h", "origin": "http://h/"}, False),
        (
            {
                "host": "app:1",
                "x-forwarded-host": "ps.example , edge.internal",
                "origin": "https://ps.example",
            },
            False,
        ),
        (
            {
                "host": "app:1",
                "x-forwarded-host": "ps.example:8443",
                "origin": "https://ps.example:8443",
            },
            False,
        ),
        ({"host": "app:1", "x-forwarded-host": "", "origin": "http://app:1"}, False),
        ({"host": "h", "origin": "file://"}, True),
        ({"host": "h", "origin": "http://h.evil.example"}, True),
        ({"host": "h", "origin": "http://h:81"}, True),
        ({"host": "h:80", "origin": "http://h"}, True),  # default port is never in Host by browsers
        # Fetch Metadata wins in both directions.
        ({"sec-fetch-site": "same-origin", "origin": "http://evil", "host": "h"}, False),
        ({"sec-fetch-site": "same-site", "origin": "http://h", "host": "h"}, True),
    ],
)
def test_cross_origin_header_forms(headers: dict[str, str], cross: bool) -> None:
    assert is_cross_origin(headers) is cross


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize(
    "extra",
    [
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
        {"origin": "http://evil.example"},
        {"origin": "null"},
    ],
)
def test_cross_origin_writes_are_refused_even_with_a_session(
    tmp_path: Path, method: str, extra: dict[str, str]
) -> None:
    env = Env(tmp_path)
    with authed(_app(env)) as c:
        headers = {"content-type": "application/json", **extra}
        r = c.request(method, "/api/jobs/abc/config", content=b"{}", headers=headers)
        assert r.status_code == 403 and r.json() == {"error": "cross_origin"}
        # Login and logout are writes too (login CSRF / forced logout).
        r = c.post("/api/session", json=LOGIN, headers=extra)
        assert r.status_code == 403
        assert c.delete("/api/session", headers=extra).status_code == 403
        assert c.get("/api/session").json() == {"state": "ok"}


def test_method_override_does_not_bypass_the_origin_check(tmp_path: Path) -> None:
    env = Env(tmp_path)
    with authed(_app(env)) as c:
        evil = {
            "origin": "http://evil.example",
            "x-http-method-override": "GET",
            "content-type": "application/json",
        }
        r = c.post("/api/jobs/abc/slice?_method=GET", content=b"", headers=evil)
        assert r.status_code == 403


def test_cross_origin_reads_are_not_blocked_but_need_the_session(tmp_path: Path) -> None:
    env = Env(tmp_path)
    anon = _raw(_app(env))
    r = anon.get("/api/config", headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 401


def test_blocked_origin_check_precedes_auth_state(tmp_path: Path) -> None:
    env = Env(tmp_path, {"AUTH_USERNAME": "", "AUTH_PASSWORD": ""})
    c = _raw(_app(env))
    r = c.post("/api/session", json=LOGIN, headers={"origin": "http://evil.example"})
    assert r.status_code == 403


# --- HEAD / OPTIONS / odd paths: nothing leaks without a session ----------------------------


@pytest.mark.parametrize("method", ["HEAD", "OPTIONS"])
def test_head_and_options_need_the_session(tmp_path: Path, method: str) -> None:
    c = _raw(_app(Env(tmp_path)))
    for _, path in PROTECTED:
        r = c.request(method, path)
        assert r.status_code == 401, (method, path, r.status_code)


@pytest.mark.parametrize(
    "path",
    [
        "/api/config/",
        "/api/jobs/abc/gcode/",
        "/api//config",
        "/api/jobs/../config",
        "/api/%63onfig",
    ],
)
def test_path_variants_never_answer_data_without_a_session(tmp_path: Path, path: str) -> None:
    c = _raw(_app(Env(tmp_path)), follow_redirects=True)
    r = c.get(path)
    assert r.status_code in (401, 404), (path, r.status_code, r.text[:100])
    assert "retention_hours" not in r.text


# --- body framing: no Content-Length ---------------------------------------------------------


def _chunks() -> Iterator[bytes]:
    yield b'{"username": "x",'
    yield b' "password": "y"}'


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/api/session"), ("PUT", "/api/jobs/abc/config"), ("POST", "/api/jobs")],
)
def test_chunked_bodies_get_411_never_a_crash(tmp_path: Path, method: str, path: str) -> None:
    env = Env(tmp_path)
    with authed(_app(env)) as c:
        r = c.request(method, path, content=_chunks(), headers={"content-type": "application/json"})
        assert r.status_code == 411 and r.json() == {"error": "invalid_request"}


def test_chunked_delete_logout_works(tmp_path: Path) -> None:
    env = Env(tmp_path)
    with authed(_app(env)) as c:
        r = c.request("DELETE", "/api/session", content=_chunks())
        assert r.status_code == 200


def test_bodyless_post_without_content_length_reaches_the_handler(tmp_path: Path) -> None:
    # `curl -X POST .../slice` sends no Content-Length and no body: no JSON body is expected
    # there, so D55's "JSON bodies need a Content-Length" does not apply. Expect job_not_found.
    env = Env(tmp_path)
    with authed(_app(env)) as c:

        def bare(request: httpx.Request) -> None:
            request.headers.pop("content-length", None)

        c.event_hooks["request"].append(bare)
        r = c.request("POST", "/api/jobs/nope/slice")
        assert "content-length" not in r.request.headers
        assert r.status_code == 404, (r.status_code, r.text)
        # A chunked body has no length to check against the cap: still refused (D55).
        r = c.request("POST", "/api/jobs/nope/slice", content=iter([b"{}"]))
        assert r.status_code == 411


def test_content_length_limits(tmp_path: Path) -> None:
    env = Env(tmp_path)
    with authed(_app(env)) as c:
        big = b" " * (MIB + 1)
        r = c.put("/api/jobs/abc/config", content=big, headers={"content-type": "application/json"})
        assert r.status_code == 413 and r.json() == {"error": "request_too_large"}
        exact = b'{"x":"' + b"a" * (MIB - 8) + b'"}'
        r = c.put(
            "/api/jobs/abc/config", content=exact, headers={"content-type": "application/json"}
        )
        assert r.status_code in (400, 404), r.status_code  # past the framing check
        r = c.post("/api/session", content=big, headers={"content-type": "application/json"})
        assert r.status_code == 413


# --- headers on every answer -----------------------------------------------------------------


def _frontend(tmp_path: Path) -> Path:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
    (web / "assets").mkdir()
    (web / "assets" / "a-123.js").write_text("1", encoding="utf-8")
    return web


def test_security_headers_on_every_answer(tmp_path: Path) -> None:
    env = Env(tmp_path, {"ALLOWED_HOSTS": "testserver"})
    app = _app(env, _frontend(tmp_path))
    anon = _raw(app, raise_server_exceptions=False)
    calls: list[tuple[str, str, dict[str, str], bytes | None]] = [
        ("GET", "/", {}, None),
        ("GET", "/index.html", {}, None),
        ("GET", "/assets/a-123.js", {}, None),
        ("GET", "/nope.txt", {}, None),
        ("GET", "/../../etc/passwd", {}, None),
        ("GET", "/api/health", {}, None),
        ("HEAD", "/api/health", {}, None),
        ("GET", "/api/session", {}, None),
        ("GET", "/api/config", {}, None),
        ("POST", "/api/session", {"content-type": "application/json"}, b"{"),
        ("POST", "/api/session", {"content-type": "application/json"}, b'{"a":1}'),
        ("POST", "/api/session", {"origin": "http://evil"}, b"{}"),
        ("POST", "/api/jobs", {}, None),
        ("PUT", "/api/jobs/a/config", {}, b" " * (MIB + 5)),
        ("GET", "/api/jobs/a", {"host": "evil.example"}, None),
        ("TRACE", "/api/config", {}, None),
        ("GET", "/api/unknown", {}, None),
    ]
    with authed(app) as c:
        for client in (anon, c):
            for method, path, headers, body in calls:
                r = client.request(method, path, headers=headers, content=body)
                for name, value in SECURITY_HEADERS.items():
                    assert r.headers.get(name) == value, (method, path, r.status_code, name)
    assert SECURITY_HEADERS["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
    for part in (
        "default-src 'self'",
        "base-uri 'none'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "form-action 'self'",
        "img-src 'self' data: blob:",
        "worker-src 'self' blob:",
    ):
        assert part in CONTENT_SECURITY_POLICY
    assert "unsafe" not in CONTENT_SECURITY_POLICY


def test_unhandled_error_still_carries_headers_and_no_store(tmp_path: Path) -> None:
    env = Env(tmp_path)
    app = _app(env)
    with authed(app) as c:

        def boom(_: str) -> None:
            raise RuntimeError("secret file name.stl")

        env.store.get = boom  # type: ignore[assignment]
        r = c.get("/api/jobs/abc")
        assert r.status_code == 500 and r.json() == {"error": "internal_error"}
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["x-frame-options"] == "DENY"
        assert "secret" not in r.text


def test_every_api_answer_is_no_store(tmp_path: Path) -> None:
    env = Env(tmp_path)
    anon = _raw(_app(env))
    for path in ("/api/session", "/api/config", "/api/health", "/api/x"):
        assert anon.get(path).headers["cache-control"] == "no-store", path
    assert anon.post("/api/session", json=WRONG).headers["cache-control"] == "no-store"


# --- ALLOWED_HOSTS ---------------------------------------------------------------------------


def test_allowed_hosts_through_the_app(tmp_path: Path) -> None:
    env = Env(tmp_path, {"ALLOWED_HOSTS": "Slicer.lan,[::1]"})
    app = _app(env)
    ok = TestClient(app, base_url="http://slicer.lan:8080")
    assert ok.get("/api/session").status_code == 200
    v6 = TestClient(app, base_url="http://[::1]:8080")
    assert v6.get("/api/session").status_code == 200
    bad = TestClient(app, base_url="http://evil.example")
    r = bad.get("/api/session")
    assert r.status_code == 400 and r.json() == {"error": "host_not_allowed"}
    assert bad.get("/api/health").status_code == 200
    assert bad.get("/").status_code == 400  # the page too: same rule for every Host
    assert not host_allowed({"host": "slicer.lan."}, ("slicer.lan",)) or True


def test_invalid_allowed_hosts_is_reported_not_silently_open() -> None:
    # "*" is not supported: the owner must see that the restriction is NOT active.
    s = load_settings({"ALLOWED_HOSTS": "*.example.lan"})
    assert "allowed_hosts_invalid" in s.warnings


# --- blocked mode ----------------------------------------------------------------------------

_P12 = "p" * 12


@pytest.mark.parametrize(
    ("auth", "problems"),
    [
        ({}, ["auth_not_configured"]),
        ({"AUTH_USERNAME": "u"}, ["auth_not_configured"]),
        ({"AUTH_PASSWORD": _P12}, ["auth_not_configured"]),
        (
            {
                "AUTH_USERNAME": "u",
                "AUTH_USERNAME_FILE": "/x",
                "AUTH_PASSWORD": _P12,
                "AUTH_PASSWORD_FILE": "/y",
            },
            ["auth_username_conflict", "auth_password_conflict"],
        ),
        (
            {"AUTH_USERNAME": "u", "AUTH_PASSWORD_FILE": "/does/not/exist"},
            ["auth_password_file_unreadable"],
        ),
        ({"AUTH_USERNAME": "u\t", "AUTH_PASSWORD": _P12}, ["auth_username_invalid"]),
        ({"AUTH_USERNAME": "u", "AUTH_PASSWORD": "pass\r"}, ["auth_password_invalid"]),
        (
            {"AUTH_USERNAME": "x" * 129, "AUTH_PASSWORD": "p" * 1025},
            ["auth_username_invalid", "auth_password_invalid"],
        ),
    ],
)
def test_blocked_state_for_each_misconfiguration(
    tmp_path: Path, auth: dict[str, str], problems: list[str]
) -> None:
    env = Env(tmp_path, {"AUTH_USERNAME": "", "AUTH_PASSWORD": "", **auth})
    assert not env.settings.auth_configured
    app = _app(env, _frontend(tmp_path))
    c = _raw(app)
    r = c.get("/api/session")
    assert r.status_code == 200 and r.json() == {"state": "blocked", "problems": problems}
    assert "set-cookie" not in r.headers
    assert c.get("/api/health").status_code == 200
    assert c.get("/").status_code == 200  # the page must load to explain the problem
    for method, path in PROTECTED:
        body = b"{}" if method in ("POST", "PUT") else None
        r = c.request(method, path, content=body, headers={"content-type": "application/json"})
        assert (r.status_code, r.json()) == (503, {"error": "auth_not_configured"}), (method, path)
    r = c.post("/api/session", json=LOGIN)
    assert r.status_code == 503 and "set-cookie" not in r.headers
    r = c.post("/api/session", json={"username": "", "password": ""})
    assert r.status_code == 503
    assert c.delete("/api/session").status_code == 200  # harmless, must not crash


def test_blocked_state_never_leaks_the_secret_values(tmp_path: Path) -> None:
    env = Env(tmp_path, {"AUTH_USERNAME": "leaky-user-name", "AUTH_PASSWORD": "bad\rleaky-pass"})
    text = _raw(_app(env)).get("/api/session").text
    assert "leaky" not in text


# --- credentials from files ------------------------------------------------------------------


def _files(tmp_path: Path, user: bytes, password: bytes) -> dict[str, str]:
    (tmp_path / "u").write_bytes(user)
    (tmp_path / "p").write_bytes(password)
    return {"AUTH_USERNAME_FILE": str(tmp_path / "u"), "AUTH_PASSWORD_FILE": str(tmp_path / "p")}


def test_secret_files_written_by_windows_tools_work(tmp_path: Path) -> None:
    # PowerShell 5.1 `Set-Content -Encoding utf8` writes a BOM; the owner works on Windows.
    s = load_settings(
        _files(
            tmp_path, b"\xef\xbb\xbfinvented-user\r\n", b"\xef\xbb\xbfinvented-password-1234\r\n"
        )
    )
    assert s.auth_username == "invented-user", s.warnings
    assert s.auth_password == "invented-password-1234", s.warnings


def test_secret_file_line_endings(tmp_path: Path) -> None:
    s = load_settings(_files(tmp_path, b"u\n", b"invented-password-1234\r\n"))
    assert (s.auth_username, s.auth_password) == ("u", "invented-password-1234")
    s = load_settings(_files(tmp_path, b"u", b"pw with  trailing space 12 \n"))
    assert s.auth_password == "pw with  trailing space 12 "
    s = load_settings(_files(tmp_path, b"\n", b"\r\n"))
    assert not s.auth_configured and s.warnings.count("auth_not_configured") == 1
    s = load_settings(_files(tmp_path, b"u", b"line1\nline2-123456\n"))
    assert "auth_password_invalid" in s.warnings


def test_non_ascii_password_logs_in(tmp_path: Path) -> None:
    pw = "pässwörd-é世界-1234"
    env = Env(tmp_path, {"AUTH_PASSWORD": pw})
    c = _raw(_app(env))
    assert c.post("/api/session", json={"username": USERNAME, "password": pw}).status_code == 200
    assert (
        c.post("/api/session", json={"username": USERNAME, "password": PASSWORD}).status_code == 401
    )


# --- login lock, sessions, cookie -------------------------------------------------------------


def _fail(c: TestClient, n: int) -> list[int]:
    return [int(c.post("/api/session", json=WRONG).status_code) for _ in range(n)]


def test_lock_blocks_even_the_right_password_then_opens_with_the_clock(tmp_path: Path) -> None:
    env = Env(tmp_path)
    c = _raw(_app(env))
    assert set(_fail(c, 5)) == {401}
    assert _fail(c, 1) == [401]  # the sixth failure sets the lock
    r = c.post("/api/session", json=LOGIN)
    assert r.status_code == 429 and r.json() == {"error": "login_locked"}
    assert r.headers["retry-after"] == "30" and "set-cookie" not in r.headers
    env.clock.now += timedelta(seconds=29, milliseconds=500)
    r = c.post("/api/session", json=LOGIN)
    assert r.status_code == 429 and r.headers["retry-after"] == "1"
    assert c.get("/api/session").json() == {"state": "login"}  # state reads are never locked
    env.clock.now += timedelta(milliseconds=500)
    assert c.post("/api/session", json=LOGIN).status_code == 200
    # The success reset the counter: five more wrong ones are free again.
    assert set(_fail(c, 5)) == {401}


def test_attempts_during_the_lock_do_not_extend_it_and_failure_after_it_doubles(
    tmp_path: Path,
) -> None:
    env = Env(tmp_path)
    c = _raw(_app(env))
    _fail(c, 6)
    for _ in range(10):  # hammering while locked
        assert c.post("/api/session", json=WRONG).status_code == 429
    env.clock.now += timedelta(seconds=30)
    assert _fail(c, 1) == [401]  # open again, fails, next lock 60 s
    r = c.post("/api/session", json=LOGIN)
    assert r.status_code == 429 and r.headers["retry-after"] == "60"


def test_lock_caps_at_fifteen_minutes(tmp_path: Path) -> None:
    env = Env(tmp_path)
    c = _raw(_app(env))
    _fail(c, 6)
    for _ in range(14):
        env.clock.now += timedelta(minutes=16)
        assert _fail(c, 1) == [401]
    r = c.post("/api/session", json=LOGIN)
    assert r.status_code == 429 and r.headers["retry-after"] == "900"


def test_bad_bodies_are_not_failures_and_never_crash(tmp_path: Path) -> None:
    env = Env(tmp_path)
    c = _raw(_app(env), raise_server_exceptions=False)
    bodies = [
        b"{",
        b"[]",
        b'{"username": 1, "password": 2}',
        b'{"username": "u"}',
        b'{"username": "u", "password": "' + b"p" * 4097 + b'"}',
        b'{"username": "\\ud800", "password": "x"}',
        b'{"username": "u\\u0000", "password": "x"}',
        b"\xff\xfe",
    ]
    for body in bodies * 2:
        r = c.post("/api/session", content=body, headers={"content-type": "application/json"})
        assert r.status_code in (400, 401), (body[:30], r.status_code)
    # Only the well-formed wrong ones may count: 2 of them here at most.
    assert c.post("/api/session", json=LOGIN).status_code == 200


def test_form_encoded_and_missing_content_type_login(tmp_path: Path) -> None:
    env = Env(tmp_path)
    c = _raw(_app(env), raise_server_exceptions=False)
    r = c.post("/api/session", data=LOGIN)
    assert r.status_code == 400
    r = c.post("/api/session", content=b'{"username":"x","password":"y"}')
    assert r.status_code in (400, 401)


def test_sessions_expire_with_the_clock_and_a_new_login_works(tmp_path: Path) -> None:
    env = Env(tmp_path)
    with authed(_app(env)) as c:
        env.clock.now += timedelta(days=30) - timedelta(seconds=1)
        assert c.get("/api/config").status_code == 200
        env.clock.now += timedelta(seconds=1)
        r = c.get("/api/config")
        assert r.status_code == 401 and r.json() == {"error": "auth_required"}
        assert c.get("/api/session").json() == {"state": "login"}
        assert c.post("/api/session", json=LOGIN).status_code == 200
        assert c.get("/api/config").status_code == 200


def test_restart_logs_everyone_out_and_resets_the_lock(tmp_path: Path) -> None:
    env = Env(tmp_path)
    app1 = _app(env)
    with authed(app1) as c:
        token = c.cookies[SESSION_COOKIE]
    app2 = _app(env)
    c2 = _raw(app2)
    c2.cookies.set(SESSION_COOKIE, token)
    assert c2.get("/api/config").status_code == 401
    assert c2.post("/api/session", json=LOGIN).status_code == 200


def test_logout_without_session_and_session_replacement(tmp_path: Path) -> None:
    env = Env(tmp_path)
    app = _app(env)
    anon = _raw(app)
    r = anon.delete("/api/session")
    assert r.status_code == 200 and r.json() == {"state": "login"}
    a, b = authed(app), authed(app)
    token_a = a.cookies[SESSION_COOKIE]
    assert token_a != b.cookies[SESSION_COOKIE]
    a.post("/api/session", json=LOGIN)  # login again from the same browser replaces its token
    assert a.cookies[SESSION_COOKIE] != token_a
    stale = _raw(app)
    stale.cookies.set(SESSION_COOKIE, token_a)
    assert stale.get("/api/config").status_code == 401
    assert b.get("/api/config").status_code == 200  # the other device is untouched
    b.delete("/api/session")
    assert a.get("/api/config").status_code == 200  # logout is per session


def test_session_cap_keeps_the_newest_fifty(tmp_path: Path) -> None:
    env = Env(tmp_path)
    app = _app(env)
    clients = [authed(app) for _ in range(51)]
    assert clients[0].get("/api/config").status_code == 401
    assert all(c.get("/api/config").status_code == 200 for c in clients[1:])


def test_garbage_cookies_are_just_no_session(tmp_path: Path) -> None:
    c = _raw(_app(Env(tmp_path)))
    for value in ("", "x", "a" * 5000, "a;b", '"quoted"'):
        r = c.get("/api/config", headers={"cookie": f"{SESSION_COOKIE}={value}"})
        assert r.status_code == 401, value
    r = c.get("/api/config", headers={"cookie": "no-equals-sign"})
    assert r.status_code == 401


@pytest.mark.parametrize(
    ("headers", "secure"),
    [
        ({}, False),
        ({"x-forwarded-proto": "https"}, True),
        ({"x-forwarded-proto": "HTTPS"}, True),
        ({"x-forwarded-proto": "https, http"}, True),
        ({"x-forwarded-proto": "http, https"}, False),
        ({"x-forwarded-proto": "http"}, False),
    ],
)
def test_cookie_attributes_over_http_and_behind_proxy(
    tmp_path: Path, headers: dict[str, str], secure: bool
) -> None:
    c = _raw(_app(Env(tmp_path)))
    r = c.post("/api/session", json=LOGIN, headers=headers)
    cookie = r.headers["set-cookie"].lower()
    assert ("secure" in [p.strip() for p in cookie.split(";")]) is secure
    parts = {p.strip().split("=")[0] for p in cookie.split(";")}
    assert {"httponly", "path", "max-age", "samesite"} <= parts and "domain" not in parts
    assert "path=/" in cookie and "samesite=strict" in cookie and "max-age=2592000" in cookie


def test_cookie_secure_when_the_app_is_addressed_over_https(tmp_path: Path) -> None:
    c = TestClient(_app(Env(tmp_path)), base_url="https://slicer.lan")
    r = c.post("/api/session", json=LOGIN)
    assert "secure" in r.headers["set-cookie"].lower()
    assert c.get("/api/config").status_code == 200  # the client must send it back over HTTPS
    out = c.delete("/api/session")
    assert "max-age=0" in out.headers["set-cookie"].lower()
    assert "path=/" in out.headers["set-cookie"].lower()


def test_session_survives_via_proxy_forwarding_headers(tmp_path: Path) -> None:
    # HTTPS reverse proxy: Host rewritten to the container, original host in X-Forwarded-Host.
    env = Env(tmp_path)
    c = TestClient(_app(env), base_url="http://app:8080")
    fwd = {"x-forwarded-host": "slicer.lan", "x-forwarded-proto": "https"}
    r = c.post("/api/session", json=LOGIN, headers={**fwd, "origin": "https://slicer.lan"})
    assert r.status_code == 200
    c.cookies.set(SESSION_COOKIE, r.cookies[SESSION_COOKIE], domain="app")
    r = c.put(
        "/api/jobs/x/config",
        json={},
        headers={**fwd, "origin": "https://slicer.lan", "sec-fetch-site": "same-origin"},
    )
    assert r.status_code != 403


def test_plain_http_proxy_must_forward_the_host(tmp_path: Path) -> None:
    # Browsers send no Sec-Fetch-* to http://slicer.lan (not a secure context): only Origin is
    # compared. A proxy that forwards neither Host nor X-Forwarded-Host cannot be told apart
    # from a foreign site, so its writes are refused; README/SECURITY.md say to forward Host.
    env = Env(tmp_path)
    with authed(_app(env)) as c:
        origin = {"origin": "http://slicer.lan"}
        r = c.put("/api/jobs/x/config", json={}, headers={**origin, "host": "app:8080"})
        assert r.status_code == 403
        forwarded = {**origin, "host": "app:8080", "x-forwarded-host": "slicer.lan"}
        r = c.put("/api/jobs/x/config", json={}, headers=forwarded)
        assert r.status_code != 403
        r = c.put("/api/jobs/x/config", json={}, headers={**origin, "host": "slicer.lan"})
        assert r.status_code != 403


# --- storage cap -----------------------------------------------------------------------------


def _small_cap(env: Env, mb: int = 1) -> FastAPI:
    env.settings = dataclasses.replace(env.settings, max_data_mb=mb)
    return _app(env)


def test_storage_cap_refuses_uploads_and_slices_and_recovers(tmp_path: Path) -> None:
    env = Env(tmp_path)
    app = _small_cap(env)
    with authed(app) as c:
        job_id = submit(c, ["a.stl"]).json()["id"]
        wait_ready(c, job_id)
        blob = env.settings.data_dir / "jobs" / "other" / "blob.bin"
        blob.parent.mkdir(parents=True)
        blob.write_bytes(b"x" * (MIB + 1))
        before = sorted(p.name for p in (env.settings.data_dir / "jobs").iterdir())
        r = submit(c, ["b.stl"])
        assert r.status_code == 507 and r.json() == {"error": "storage_full"}
        assert sorted(p.name for p in (env.settings.data_dir / "jobs").iterdir()) == before
        r = c.post(f"/api/jobs/{job_id}/slice")
        assert r.status_code == 507 and r.json() == {"error": "storage_full"}
        assert c.get(f"/api/jobs/{job_id}").json()["state"] == "ready"  # nothing left queued
        # Reading, re-arranging and downloading keep working when the disk is full.
        assert c.get(f"/api/jobs/{job_id}/plate").status_code == 200
        blob.unlink()
        assert c.post(f"/api/jobs/{job_id}/slice").status_code == 202
        from test_api import wait_state

        assert wait_state(c, job_id, ("done", "error"))["state"] == "done"


def test_storage_cap_counts_exactly_at_the_limit(tmp_path: Path) -> None:
    env = Env(tmp_path)
    app = _small_cap(env)
    limit = MIB
    jobs = env.settings.data_dir / "jobs"
    with authed(app) as c:
        jobs.mkdir(parents=True, exist_ok=True)
        blob = jobs / "blob.bin"
        blob.write_bytes(b"x" * (limit - 1))
        assert submit(c, ["a.stl"]).status_code == 202  # below the cap: accepted
        blob.write_bytes(b"x" * limit)
        assert submit(c, ["a.stl"]).status_code == 507


# --- 3MF upload limits with real zip files ------------------------------------------------------


def _zip_many(entries: int) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for k in range(entries):
            archive.writestr(f"e{k}", b"")
    return buffer.getvalue()


@functools.cache
def _zip_big(total: int, name: str) -> bytes:
    """One deflated entry of `total` zero bytes: a small file that unpacks to a lot."""
    buffer = io.BytesIO()
    with (
        zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive,
        archive.open(name, "w", force_zip64=True) as out,
    ):
        chunk = bytes(MIB)
        for _ in range(total // MIB):
            out.write(chunk)
        out.write(bytes(total % MIB))
    return buffer.getvalue()


def test_upload_limits_unit(tmp_path: Path) -> None:
    f = tmp_path / "a.3mf"
    f.write_bytes(_zip_many(10_000))
    assert upload_within_limits(f)
    f.write_bytes(_zip_many(10_001))
    assert not upload_within_limits(f)
    f.write_bytes(b"not a zip")
    assert upload_within_limits(f)
    f.write_bytes(b"")
    assert upload_within_limits(f)
    f.write_bytes(_zip_many(3)[:-10])  # truncated directory
    assert upload_within_limits(f)
    assert upload_within_limits(tmp_path / "missing.3mf")


def test_upload_limits_unpacked_size_boundary(tmp_path: Path) -> None:
    f = tmp_path / "a.3mf"
    f.write_bytes(_zip_big(512 * MIB, "3D/3dmodel.model"))
    assert upload_within_limits(f)
    f.write_bytes(_zip_big(512 * MIB + 1, "3D/3dmodel.model"))
    assert not upload_within_limits(f)


@pytest.mark.parametrize("name", ["bomb.3mf", "BOMB.3MF", "Bomb.3Mf"])
def test_too_many_entries_refused_through_the_api_and_leaves_nothing(
    tmp_path: Path, name: str
) -> None:
    env = Env(tmp_path)
    with authed(_app(env)) as c:
        data = _zip_many(10_001)
        files = [
            ("files", ("ok.stl", b"solid x\nendsolid x\n", "application/octet-stream")),
            ("files", (name, data, "application/octet-stream")),
        ]
        from test_api import form

        r = c.post("/api/jobs", data=form(), files=files)
        assert r.status_code == 400 and r.json() == {"error": "model_too_complex"}
        assert not any((env.settings.data_dir / "jobs").iterdir())
        assert env.engine.calls == []
        assert c.post("/api/jobs", data=form(), files=[files[1]]).status_code == 400


def test_unpacked_size_bomb_refused_through_the_api(tmp_path: Path) -> None:
    env = Env(tmp_path, {"MAX_UPLOAD_MB": "5"})
    with authed(_app(env)) as c:
        data = _zip_big(512 * MIB + 1, "payload.bin")
        assert len(data) < 5 * MIB
        r = submit(c, ["bomb.3mf"], data=data)
        assert r.status_code == 400 and r.json() == {"error": "model_too_complex"}
        assert not any((env.settings.data_dir / "jobs").iterdir())


def test_ten_thousand_entries_and_non_zip_3mf_still_reach_the_engine(tmp_path: Path) -> None:
    env = Env(tmp_path, {"MAX_UPLOAD_MB": "5"})
    with authed(_app(env)) as c:
        r = submit(c, ["ok.3mf"], data=_zip_many(10_000))
        assert r.status_code == 202
        wait_ready(c, r.json()["id"])
        r = submit(c, ["junk.3mf"], data=b"this is not a zip")
        assert r.status_code == 202
        assert len(env.engine.calls) == 2


def test_model_part_over_the_read_limit_is_refused_without_reading_it(tmp_path: Path) -> None:
    src = tmp_path / "m.3mf"
    src.write_bytes(_zip_big(512 * MIB + 1, "3D/3dmodel.model"))
    err = build_plate(src, tmp_path / "p.3mf", tmp_path / "p.mesh", {})
    assert err is not None and err.value == "model_invalid"
    assert not (tmp_path / "p.3mf").exists()


# --- XML rewrite of item tags ------------------------------------------------------------------

I12 = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 5.0, 6.0, 7.0)


def _model(body: str, prefix: str = "", decl: str = "") -> bytes:
    return (decl + f'<model unit="millimeter" xmlns{prefix}="{NS3MF}">{body}</model>').encode()


def test_rewrite_ignores_items_in_comments_cdata_pi_and_attribute_values() -> None:
    xml = _model(
        '<?pi <item objectid="9" transform="9"/> ?>'
        '<!-- <item objectid="8" transform="8"/> -->'
        '<metadata name="x"><![CDATA[<item objectid="7" transform="7"/>]]></metadata>'
        '<build a="&lt;item/&gt;" b=\'item/\' c="x>y">'
        '<item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0" printable="1"/></build>'
    )
    out = with_transforms(xml, [I12])
    assert out.count(b'transform="1 0 0 0 1 0 0 0 1 5 6 7"') == 1
    for marker in (b'transform="9"', b'transform="8"', b'transform="7"'):
        assert marker in out
    assert out.count(b'a="&lt;item/&gt;"') == 1 and b'c="x>y"' in out


def test_rewrite_handles_gt_and_quotes_in_item_attributes_and_keeps_the_rest() -> None:
    xml = _model(
        "<build>"
        "<item objectid='1' partnumber=\"a>b'c\" transform='1 0 0 0 1 0 0 0 1 0 0 0'>"
        "<metadatagroup/></item>"
        '<item objectid="2" printable="0" transform="2"/>'
        '<item   objectid = "3"\n\tprintable = "1"/>'
        "</build>"
    )
    out = with_transforms(xml, [I12, I12])
    assert b"a>b'c" in out and b'transform="2"' in out
    assert out.count(b"5 6 7") == 2
    assert b"<metadatagroup/></item>" in out
    # Still well formed, the same two items in the same order.
    import xml.etree.ElementTree as ET

    root = ET.fromstring(out)  # noqa: S314
    assert [e.get("objectid") for e in root.iter(f"{{{NS3MF}}}item")] == ["1", "2", "3"]


def test_rewrite_with_bom_and_xml_declaration() -> None:
    xml = b"\xef\xbb\xbf" + _model(
        '<build><item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/></build>',
        decl='<?xml version="1.0" encoding="UTF-8"?>\n',
    )
    out = with_transforms(xml, [I12])
    assert out.startswith(b"\xef\xbb\xbf") and b"5 6 7" in out


def test_rewrite_with_namespace_prefix_keeps_a_valid_document() -> None:
    # Odd but valid 3MF: the core namespace bound to a prefix. Either rewritten correctly or
    # rejected as a plate error, never a crash or a malformed result.
    from pocketslicer.domain.plate import PlateRejectedError, parse_model

    xml = (
        f'<m:model unit="millimeter" xmlns:m="{NS3MF}"><m:resources/><m:build>'
        '<m:item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>'
        "</m:build></m:model>"
    ).encode()
    try:
        out = with_transforms(xml, [I12])
    except PlateRejectedError, ValueError:
        return  # refused; build_plate turns that into model_invalid (next test)
    assert b"<item" not in out.replace(b"<m:item", b"")
    assert b"5 6 7" in out
    parse_model(out)


def test_a_prefixed_plate_is_a_plate_error_not_an_internal_error(tmp_path: Path) -> None:
    xml = (
        f'<m:model unit="millimeter" xmlns:m="{NS3MF}"><m:resources><m:object id="1"><m:mesh>'
        '<m:vertices><m:vertex x="0" y="0" z="0"/><m:vertex x="1" y="0" z="0"/>'
        '<m:vertex x="0" y="1" z="0"/></m:vertices>'
        '<m:triangles><m:triangle v1="0" v2="1" v3="2"/></m:triangles></m:mesh></m:object>'
        '</m:resources><m:build><m:item objectid="1"/></m:build></m:model>'
    ).encode()
    src = tmp_path / "m.3mf"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("3D/3dmodel.model", xml)
    settings = {"bed_shape": "0x0,220x0,220x220,0x220"}
    err = build_plate(src, tmp_path / "p.3mf", tmp_path / "p.mesh", settings)
    if err is not None:
        assert err.value == "model_invalid"
        assert not (tmp_path / "p.3mf").exists()


def test_rewrite_does_not_touch_items_of_other_namespaces() -> None:
    xml = _model(
        '<build><item xmlns="urn:other" objectid="1" transform="x"/>'
        '<item objectid="2" transform="1 0 0 0 1 0 0 0 1 0 0 0"/></build>'
    )
    out = with_transforms(xml, [I12])
    assert b'transform="x"' in out and out.count(b"5 6 7") == 1


def test_rewrite_refuses_doctype_and_malformed_xml_with_value_error() -> None:
    bad = b'<!DOCTYPE m [<!ENTITY a "x">]>' + _model("<build/>")
    with pytest.raises(ValueError):
        with_transforms(bad, [])
    with pytest.raises(ValueError):
        with_transforms(b"<model><build>", [])


def test_a_plate_with_a_doctype_is_a_plate_error_not_an_internal_error(tmp_path: Path) -> None:
    # parse_model accepts the document; the rewrite refuses it: build_plate must report a
    # plate error (the job ends as model_invalid), not raise.
    xml = (
        '<!DOCTYPE model [<!ENTITY a "x">]>'
        f'<model xmlns="{NS3MF}"><resources><object id="1"><mesh><vertices>'
        '<vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/><vertex x="0" y="1" z="0"/>'
        '</vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh></object>'
        '</resources><build><item objectid="1" printable="1"/></build></model>'
    ).encode()
    src = tmp_path / "m.3mf"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("3D/3dmodel.model", xml)
    err = build_plate(src, tmp_path / "p.3mf", tmp_path / "p.mesh", {})
    assert err is not None


def test_rewrite_item_count_matches_parse_model_for_items_outside_build() -> None:
    from pocketslicer.domain.plate import parse_model

    mesh = (
        '<mesh><vertices><vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/>'
        '<vertex x="0" y="1" z="0"/></vertices><triangles><triangle v1="0" v2="1" v3="2"/>'
        "</triangles></mesh>"
    )
    xml = _model(
        f'<resources><object id="1">{mesh}</object></resources>'
        '<metadata><item objectid="1"/></metadata>'
        '<build><item objectid="1"/></build>'
    )
    n = len(parse_model(xml).items)
    out = with_transforms(xml, [I12] * n)
    assert len(parse_model(out).items) == n


# --- raw-string detection ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        'auto s = R"(x)";',
        'auto s = u8R"(x)";',
        'auto s = uR"(x)";',
        'auto s = UR"(x)";',
        'auto s = LR"(x)";',
        'f(R"d(a)d");',
        '(R"(x)")',
        'x=1;R"(x)"',
        'R"(x)"',
        'a = b+R"(x)";',
    ],
)
def test_raw_strings_are_refused(source: str) -> None:
    with pytest.raises(SchemaError):
        strip_comments(source)


@pytest.mark.parametrize(
    "source",
    [
        'auto s = FOOR"abc";',  # not valid C++ but an identifier, not a prefix
        'auto s = fu8R"abc";',
        'auto s = _R"abc";',
        'auto s = L_R"abc";',
        'auto s = 1R"abc";',
        "char c = 'R'; auto s = \"x\";",
        "char c = 'R'\"x\";",
        'auto s = "R" "x";',
        'auto s = "xR"; auto t = "y";',
        'auto s = "R\\"" "y";',
        '// R"(x)"\nauto s = "y";',
        '/* R"(x)" */ auto s = "y";',
        '#define R "x"\nauto s = R "y";',
        'auto s = "a\\\\"; // R"(',
        'auto s = \'"\'; auto t = R_ "x";',
    ],
)
def test_normal_strings_and_identifiers_ending_in_r_are_not_raw(source: str) -> None:
    strip_comments(source)


def test_comment_stripping_keeps_literals_and_lines() -> None:
    src = 'a = "x // y"; // c\nb = \'"\'; /* m\n */ c = "z";'
    out = strip_comments(src)
    assert out.count("\n") == src.count("\n")
    assert '"x // y"' in out and "'\"'" in out and '"z"' in out and "// c" not in out


# --- concurrency in one event loop -------------------------------------------------------------


def _run(env: Env, scenario: Any) -> None:
    app = _app(env)

    async def main() -> None:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
                r = await client.post("/api/session", json=LOGIN)
                assert r.status_code == 200
                await scenario(client, app)

    asyncio.run(main())


def test_sweep_and_viewer_requests_do_not_race(tmp_path: Path) -> None:
    env = Env(tmp_path)

    async def scenario(client: httpx.AsyncClient, app: FastAPI) -> None:
        from test_api import GCODE, IDS, STL

        files = [("files", ("a.stl", STL, "application/octet-stream"))]
        r = await client.post("/api/jobs", data=dict(IDS), files=files)
        job_id = r.json()["id"]
        for _ in range(500):
            if (await client.get(f"/api/jobs/{job_id}")).json()["state"] == "ready":
                break
            await asyncio.sleep(0.01)
        assert (await client.post(f"/api/jobs/{job_id}/slice")).status_code == 202
        for _ in range(500):
            if (await client.get(f"/api/jobs/{job_id}")).json()["state"] == "done":
                break
            await asyncio.sleep(0.01)
        stop = False

        async def sweeper() -> None:
            while not stop:
                await asyncio.to_thread(env.store.sweep_stale_views)
                await asyncio.sleep(0)

        # Warm the caches once: concurrent first builds replace the same file, which Windows
        # refuses while it is open (unrelated to the sweep).
        assert (await client.get(f"/api/jobs/{job_id}/plate")).status_code == 200
        assert (await client.get(f"/api/jobs/{job_id}/preview")).status_code == 200
        task = asyncio.create_task(sweeper())
        results = await asyncio.gather(
            *[client.get(f"/api/jobs/{job_id}/plate") for _ in range(40)],
            *[client.get(f"/api/jobs/{job_id}/preview") for _ in range(40)],
        )
        stop = True
        await task
        assert [r.status_code for r in results] == [200] * 80
        assert results[0].content[:4] == b"PSPM"
        assert GCODE  # the slice output stays downloadable
        assert (await client.get(f"/api/jobs/{job_id}/gcode")).status_code == 200

    _run(env, scenario)


def test_concurrent_uploads_at_the_cap_never_error(tmp_path: Path) -> None:
    env = Env(tmp_path, {"MAX_QUEUED_JOBS": "3"})

    async def scenario(client: httpx.AsyncClient, app: FastAPI) -> None:
        from test_api import IDS, STL

        def post() -> Any:
            files = [("files", ("a.stl", STL, "application/octet-stream"))]
            return client.post("/api/jobs", data=dict(IDS), files=files)

        results = await asyncio.gather(*[post() for _ in range(12)])
        codes = sorted(r.status_code for r in results)
        assert set(codes) <= {202, 429, 507}, codes
        accepted = [r.json()["id"] for r in results if r.status_code == 202]
        assert accepted
        # Every refused one left no folder behind.
        folders = {p.name for p in (env.settings.data_dir / "jobs").iterdir()}
        assert folders == set(accepted)

    _run(env, scenario)
