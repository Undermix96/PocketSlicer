"""Screenshots of the prototype UI at 390 and 1440 px, in English and Italian, plus viewer checks.

Runs inside the Playwright container of tests/e2e/compose.e2e.yaml (profile "screens"): it opens
the page, tries a refused value, shows the plate (P5, D27), changes a setting (the plate is
arranged again), slices and opens the layer viewer (D28), saving start, refused, plate and layers
screens to /e2e/out/. It also checks that the viewers draw something (WebGL in software) and that
the page's preview decoder (frontend/viewer/formats.js) reads the same data as the Python one.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, expect, sync_playwright
from preview_codec import decode_preview

APP_URL = os.environ.get("APP_URL", "http://pocketslicer:8080")
OUT = Path("/e2e/out")
SIZES = {"mobile-390": (390, 844), "desktop-1440": (1440, 900)}
LOCALES = {"en": "en-US", "it": "it-IT"}
# Software WebGL in headless Chromium (no GPU in the container).
CHROMIUM_ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]

# Distinct colours drawn in a canvas: a blank or failed viewer has one or two.
CANVAS_COLOURS = """(selector) => {
  const source = document.querySelector(selector + " canvas");
  if (!source) return 0;
  const copy = document.createElement("canvas");
  copy.width = 160; copy.height = 120;
  const ctx = copy.getContext("2d");
  ctx.drawImage(source, 0, 0, copy.width, copy.height);
  const data = ctx.getImageData(0, 0, copy.width, copy.height).data;
  const seen = new Set();
  for (let i = 0; i < data.length; i += 4) {
    seen.add(((data[i] >> 3) << 10) | ((data[i + 1] >> 3) << 5) | (data[i + 2] >> 3));
  }
  return seen.size;
}"""

JS_DECODE = """async (jobId) => {
  const { decodePreview } = await import("./viewer/formats.js");
  const buffer = await (await fetch(`/api/jobs/${jobId}/preview`)).arrayBuffer();
  const p = decodePreview(buffer);
  const sum = p.xy.reduce((a, v) => a + v, 0);
  return { types: p.types, layers: p.layerZ.length, paths: p.pathType.length,
           vertices: p.xy.length / 2, sum, z: Array.from(p.layerZ) };
}"""


def check_decoders_agree(page: Page) -> str:
    job_id = page.evaluate("() => currentJob")
    data = page.request.get(f"{APP_URL}/api/jobs/{job_id}/preview").body()
    py = decode_preview(data)
    js: dict[str, Any] = page.evaluate(JS_DECODE, job_id)
    vertices = [pt for layer in py.layers for path in layer.paths for pt in path.points]
    total = sum(x + y for x, y in vertices)
    assert js["types"] == py.types, (js["types"], py.types)
    assert js["layers"] == len(py.layers)
    assert js["paths"] == sum(len(layer.paths) for layer in py.layers)
    assert js["vertices"] == len(vertices)
    # float32 sums in JS vs float64 in Python: compare relatively.
    assert abs(js["sum"] - total) <= 1e-4 * max(1.0, abs(total)), (js["sum"], total)
    assert all(abs(a - b.z) < 1e-4 for a, b in zip(js["z"], py.layers, strict=True))
    return f"{js['layers']} layers, {js['vertices']} vertices"


def check_without_webgl(p: Any) -> str:
    """No WebGL: a fixed message, and the page still slices, twice (independent review)."""
    browser = p.chromium.launch(args=["--disable-3d-apis"])
    page = browser.new_page(viewport={"width": 390, "height": 844}, locale="en-US")
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(APP_URL)
    expect(page.locator("#slice")).to_be_enabled(timeout=30_000)
    for round_ in range(2):
        # A different file each round: choosing the same file again fires no change event.
        model = ("cube-20mm-invented.stl", "pyramid-15mm-invented.stl")[round_]
        page.set_input_files("#files", f"/fixtures/{model}")
        expect(page.locator("#job")).to_be_hidden()  # new files drop the old job panel
        page.click("#slice")
        expect(page.locator("#slice-plate")).to_be_enabled(timeout=120_000)
        expect(page.locator("#viewer-unavailable")).to_be_visible()
        expect(page.locator("#plate-view")).to_be_hidden()
        if round_ == 1:
            with page.expect_response(
                lambda r: r.url.endswith("/config") and r.request.method == "PUT"
            ):
                page.fill("#param-layer_height", "0.25")
                page.locator("#param-layer_height").dispatch_event("change")
            expect(page.locator("#slice-plate")).to_be_enabled(timeout=120_000)
        page.click("#slice-plate")
        expect(page.locator("#actions")).to_be_visible(timeout=180_000)
        expect(page.locator("#gcode-block")).to_be_hidden()
    page.screenshot(path=OUT / "mobile-390-en-no-webgl.png", full_page=True)
    browser.close()
    assert not errors, f"no WebGL: page errors {errors}"
    return "two jobs and a settings change without WebGL"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(args=CHROMIUM_ARGS)
        for size_name, (width, height) in SIZES.items():
            for lang, locale in LOCALES.items():
                name = f"{size_name}-{lang}"
                page = browser.new_page(
                    viewport={"width": width, "height": height},
                    locale=locale,
                    device_scale_factor=2,
                )
                errors: list[str] = []
                console: list[str] = []
                page.on("pageerror", lambda exc, errors=errors: errors.append(str(exc)))
                page.on(
                    "console",
                    lambda msg, console=console: console.append(f"{msg.type}: {msg.text}"),
                )
                page.goto(APP_URL)
                expect(page.locator("#slice")).to_have_text(
                    "Show the plate" if lang == "en" else "Mostra il piatto"
                )
                # Enabled only once the preset values are loaded. (A <fieldset disabled> counts
                # as enabled for Playwright, so it cannot be the wait.)
                expect(page.locator("#slice")).to_be_enabled(timeout=30_000)
                expect(page.locator("#param-layer_height")).to_be_enabled()
                page.screenshot(path=OUT / f"{name}-start.png", full_page=True)
                page.set_input_files(
                    "#files",
                    ["/fixtures/cube-20mm-invented.stl", "/fixtures/pyramid-15mm-invented.stl"],
                )
                # A value the backend refuses (above the schema maximum), then a valid one.
                page.fill("#param-brim_width", "500")
                page.click("#slice")
                expect(page.locator("#form-error")).to_be_visible(timeout=30_000)
                page.screenshot(path=OUT / f"{name}-refused.png", full_page=True)
                page.fill("#param-brim_width", "5")
                page.click("#slice")
                expect(page.locator("#plate-view canvas")).to_be_visible(timeout=120_000)
                expect(page.locator("#slice-plate")).to_be_enabled(timeout=120_000)
                page.wait_for_timeout(500)
                plate_colours = page.evaluate(CANVAS_COLOURS, "#plate-view")
                assert plate_colours > 8, f"{name}: plate viewer looks blank ({plate_colours})"
                page.locator("#plate-block").scroll_into_view_if_needed()
                page.screenshot(path=OUT / f"{name}-plate.png", full_page=True)
                # A setting changed after the upload: the plate is arranged again (D27).
                with page.expect_response(
                    lambda r: r.url.endswith("/config") and r.request.method == "PUT",
                    timeout=10_000,
                ) as changed:
                    page.fill("#param-layer_height", "0.15")
                    page.locator("#param-layer_height").dispatch_event("change")
                assert changed.value.status == 202, changed.value.status
                expect(page.locator("#param-layer_height-changed")).to_be_visible()
                expect(page.locator("#slice-plate")).to_be_enabled(timeout=120_000)
                page.click("#slice-plate")
                try:
                    expect(page.locator("#gcode-view canvas")).to_be_visible(timeout=180_000)
                except AssertionError:
                    page.screenshot(path=OUT / f"{name}-FAILED.png", full_page=True)
                    print("state:", page.text_content("#job-state"))
                    print("detail:", page.text_content("#job-detail"))
                    print("unavailable shown:", page.is_visible("#viewer-unavailable"))
                    print("errors:", errors, "console:", console[-20:])
                    raise
                expect(page.locator("#legend li").first).to_be_visible(timeout=30_000)
                # A layer in the middle: lines below, detail on the selected layers.
                total = int(page.get_attribute("#layer", "max") or "1")
                page.locator("#layer").fill(str(max(1, total // 2)))
                page.wait_for_timeout(500)
                layer_colours = page.evaluate(CANVAS_COLOURS, "#gcode-view")
                assert layer_colours > 8, f"{name}: layer viewer looks blank ({layer_colours})"
                expect(page.locator("#layer-label")).not_to_be_empty()
                page.locator("#gcode-block").scroll_into_view_if_needed()
                page.screenshot(path=OUT / f"{name}-layers.png", full_page=True)
                report[name] = {
                    "plate_colours": plate_colours,
                    "layer_colours": layer_colours,
                    "layers": total,
                    "decoders": check_decoders_agree(page),
                    "page_errors": errors,
                }
                assert not errors, f"{name}: page errors {errors}"
                page.close()
        browser.close()
        report["no-webgl"] = check_without_webgl(p)
    print(json.dumps(report, indent=2))
    print("screenshots:", sorted(f.name for f in OUT.glob("*.png")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
