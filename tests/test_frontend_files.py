"""How the built web app is served (D45): cache headers and the manifest type."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from pocketslicer.api import FrontendFiles


def client(tmp_path: Path) -> TestClient:
    (tmp_path / "assets").mkdir()
    for name in ("index.html", "sw.js", "manifest.webmanifest", "assets/app-abc123.js"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    app = FastAPI()
    app.mount("/", FrontendFiles(directory=tmp_path, html=True))
    return TestClient(app)


def test_only_hashed_assets_are_kept_without_asking(tmp_path: Path) -> None:
    c = client(tmp_path)
    for path in ("/", "/index.html", "/sw.js", "/manifest.webmanifest"):
        response = c.get(path)
        assert response.status_code == 200, path
        assert response.headers["cache-control"] == "no-cache", path
    asset = c.get("/assets/app-abc123.js")
    assert "immutable" in asset.headers["cache-control"]


def test_manifest_type_and_revalidation(tmp_path: Path) -> None:
    c = client(tmp_path)
    manifest = c.get("/manifest.webmanifest")
    assert manifest.headers["content-type"] == "application/manifest+json"
    again = c.get("/index.html", headers={"if-none-match": c.get("/index.html").headers["etag"]})
    assert again.status_code == 304 and again.headers["cache-control"] == "no-cache"
    assert c.get("/assets/missing.js").status_code == 404
