"""The web app in a real browser against the e2e stack: flows, accessibility and screenshots.

Runs inside the Playwright container of tests/e2e/compose.e2e.yaml (profile "ui"), with the real
engine and the fake Moonraker. At 390 and 1440 px, in English and Italian: upload, quick settings,
the settings screen (confirmation, invalid value, greyed field, search, only changed), slicing,
the layer viewer, sending with its confirmation, resume after a reload (D48). Then once each: an
engine refusal (D26), no WebGL, keyboard only, no printer, and the service worker (D45). Every
screen is checked with axe-core, for horizontal overflow and, on the phone, for 44 px targets.
Screenshots go to /e2e/out/.

Exit code 1 when any check fails.
"""

from __future__ import annotations

import json
import os
import re
import sys
import traceback
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Page, expect, sync_playwright

APP_URL = os.environ.get("APP_URL", "http://pocketslicer:8080")
NOPRINTER_URL = os.environ.get("NOPRINTER_URL", "http://app-noprinter:8080")
NOAUTH_URL = os.environ.get("NOAUTH_URL", "http://app-noauth:8080")
# Invented credentials of the e2e stack (D52).
USERNAME = os.environ.get("E2E_USERNAME", "invented-e2e-user")
PASSWORD = os.environ.get("E2E_PASSWORD", "invented-e2e-password-1234")
MOONRAKER_URL = os.environ.get("MOONRAKER_URL", "http://moonraker:7125")
OUT = Path("/e2e/out")
AXE = Path("/axe/axe.min.js")
FIXTURES = Path("/fixtures")
MODELS = [
    str(FIXTURES / "cube-20mm-invented.stl"),
    str(FIXTURES / "pyramid-15mm-invented.stl"),
]
SIZES = {
    "mobile-390": (390, 844),
    "desktop-1440": (1440, 900),
    "mobile-360": (360, 640),
    "tablet-1024": (1024, 768),
}
MAIN = ("mobile-390", "desktop-1440")
LOCALES = {"en": "en-US", "it": "it-IT"}
# Software WebGL in headless Chromium (no GPU in the container).
CHROMIUM = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
SLOW = 180_000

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

# Visible controls smaller than 44 px (ui-guidelines §5). Links inside running text are exempt.
SMALL_TARGETS = """() => {
  const out = [];
  const scope = document.querySelector("dialog[open]") ?? document.body;
  for (const el of scope.querySelectorAll("button, input, select, textarea, summary, a.button")) {
    if (el.type === "file" || el.closest("[hidden]")) continue;
    const box = el.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) continue;
    if (box.height < 43.5 || box.width < 43.5) {
      out.push(`${el.tagName} "${(el.textContent || el.ariaLabel || el.id).trim().slice(0, 30)}" `
        + `${Math.round(box.width)}x${Math.round(box.height)}`);
    }
  }
  return out;
}"""

OVERFLOW = "() => document.documentElement.scrollWidth - window.innerWidth"

# The settings list is a table in disguise: the labels start at one x and the fields at another,
# on every row (P6 owner test, 2026-12-02: the fields were ragged).
ROW_ALIGNMENT = """() => {
  const rows = [...document.querySelectorAll('.settings-list .row:not(.wide)')]
    .filter((r) => r.offsetParent !== null);
  const spread = (xs) => (xs.length ? Math.max(...xs) - Math.min(...xs) : 0);
  const first = (r) => r.querySelector('.row-control').firstElementChild;
  return {
    rows: rows.length,
    labels: spread(rows.map((r) => r.querySelector('.row-name').getBoundingClientRect().left)),
    fields: spread(rows.map((r) => first(r).getBoundingClientRect().left)),
    columns: spread(rows.map((r) => r.querySelector('.row-control').getBoundingClientRect().left)),
    right: spread(rows.map((r) => r.querySelector('.row-control').getBoundingClientRect().right)),
  };
}"""

failures: list[str] = []
passed: list[str] = []


def check(name: str, fn: Callable[[], Any]) -> None:
    try:
        fn()
        passed.append(name)
    except Exception as exc:
        failures.append(f"{name}: {type(exc).__name__}: {str(exc)[:900]}")
        traceback.print_exc()


def audit(page: Page, label: str, phone: bool) -> None:
    """axe-core (no serious or critical violation), no sideways scroll, big enough targets."""
    page.wait_for_timeout(250)
    # Through evaluate, not a <script> tag: the app's CSP refuses inline scripts (D55).
    if not page.evaluate("() => typeof axe !== 'undefined'"):
        page.evaluate(AXE.read_text(encoding="utf-8") + "\n;true")
    result = page.evaluate(
        "async () => await axe.run(document, "
        "{ runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] })"
    )
    bad = [
        f"{v['id']} ({v['impact']}): {[n['target'] for n in v['nodes']][:4]}"
        for v in result["violations"]
        if v["impact"] in ("serious", "critical")
    ]
    assert not bad, f"{label}: axe {bad}"
    assert page.evaluate(OVERFLOW) <= 0, f"{label}: sideways scroll"
    align = page.evaluate(ROW_ALIGNMENT)
    assert max(align["labels"], align["fields"], align["columns"], align["right"]) <= 1, (
        f"{label}: settings rows are not aligned {align}"
    )
    if phone:
        small = page.evaluate(SMALL_TARGETS)
        assert not small, f"{label}: targets under 44 px {small[:8]}"


class Run:
    """One page with its errors collected and screenshots named after the run."""

    def __init__(self, browser: Browser, name: str, size: str, locale: str, url: str) -> None:
        self.name = name
        self.phone = size.startswith("mobile")
        self.url = url
        width, height = SIZES[size]
        self.context = browser.new_context(
            viewport={"width": width, "height": height},
            locale=locale,
            device_scale_factor=2 if self.phone else 1,
            has_touch=self.phone,
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(30_000)
        self.errors: list[str] = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        # D55: any Content Security Policy violation fails the run.
        self.page.on(
            "console",
            lambda m: self.errors.append(m.text) if "Content Security Policy" in m.text else None,
        )

    def open(self) -> Page:
        self.page.goto(self.url)
        login(self.page)
        expect(self.page.get_by_test_id("all-settings")).to_be_visible()
        return self.page

    def shot(self, label: str) -> None:
        self.page.wait_for_timeout(300)
        self.page.screenshot(path=OUT / f"{self.name}-{label}.png")

    def audit(self, label: str) -> None:
        self.shot(label)
        audit(self.page, f"{self.name} {label}", self.phone)

    def upload(self) -> None:
        page = self.page
        page.get_by_test_id("files").first.set_input_files(MODELS)
        expect(page.locator(".plate-chip")).to_be_visible(timeout=SLOW)

    def slice(self) -> None:
        self.slice_button_click()
        expect(self.page.get_by_test_id("layer")).to_be_visible(timeout=SLOW)

    def slice_button_click(self) -> None:
        button = self.page.get_by_test_id("slice")
        expect(button).to_be_enabled(timeout=SLOW)
        button.click()

    def close(self) -> None:
        errors = self.errors
        self.context.close()
        assert not errors, f"{self.name}: page errors {errors[:5]}"


def login(page: Page, password: str = PASSWORD) -> None:
    """Logs in through the login screen (D52)."""
    screen = page.get_by_test_id("login")
    expect(screen).to_be_visible()
    screen.get_by_label(re.compile("Username|Nome utente")).fill(USERNAME)
    screen.get_by_label("Password").fill(password)
    screen.get_by_role("button", name=re.compile("Log in|Accedi")).click()
    if password == PASSWORD:
        expect(screen).to_have_count(0)


def login_screens(browser: Browser, size: str, lang: str) -> None:
    """Login over plain HTTP with its warning, a wrong password, and the blocked page (D52, D53)."""
    run = Run(browser, f"{size}-{lang}-login", size, LOCALES[lang], APP_URL)
    page = run.page
    page.goto(APP_URL)
    expect(page.get_by_test_id("login")).to_be_visible()
    expect(page.get_by_test_id("http-warning")).to_be_visible()  # plain HTTP (D53)
    run.audit("login")
    login(page, "wrong-invented")
    expect(page.get_by_test_id("login-error")).to_be_visible()
    run.audit("login-error")
    login(page)
    expect(page.get_by_test_id("all-settings")).to_be_visible()
    run.close()

    blocked = Run(browser, f"{size}-{lang}-blocked", size, LOCALES[lang], NOAUTH_URL)
    blocked.page.goto(NOAUTH_URL)
    expect(blocked.page.get_by_test_id("blocked")).to_be_visible()
    expect(blocked.page.get_by_text("AUTH_PASSWORD", exact=False).first).to_be_visible()
    blocked.audit("blocked")
    blocked.close()


def session_expiry(browser: Browser) -> None:
    """A session that ends mid-work: the login opens over the app and the work stays (D52)."""
    run = Run(browser, "session-expiry", "mobile-390", "en-US", APP_URL)
    page = run.open()
    run.upload()
    quick(page, "infill")
    with page.expect_response(
        lambda r: r.url.endswith("/config") and r.request.method == "PUT"
    ) as put:
        set_value(page, "fill_density", "33%")
    assert put.value.status == 202, put.value.status
    page.locator(".quick-panel .panel-head button").click()
    # Wait for the re-arranged plate first: once the cookie is gone the job poll waits for the
    # login too, so the button would stay disabled behind it.
    expect(page.get_by_test_id("slice")).to_be_enabled(timeout=SLOW)
    run.context.clear_cookies()  # the server forgets nothing; the browser loses the cookie
    page.get_by_test_id("slice").click()
    expect(page.get_by_test_id("login")).to_be_visible()
    expect(page.get_by_test_id("http-warning")).to_be_visible()
    run.audit("login-again")
    login(page)
    # The slice that was refused is sent again after the login, with the change kept.
    expect(page.get_by_test_id("layer")).to_be_visible(timeout=SLOW)
    page.goto(APP_URL)
    expect(page.get_by_test_id("all-settings")).to_be_visible()  # the cookie persists
    page.get_by_role("button", name="Prepare").first.click()
    expect(page.get_by_test_id("tile-infill")).to_have_class("tile changed")  # the change kept
    page.locator("#sheet-tab-presets").click()  # phone: the footer is in the presets sheet
    page.get_by_test_id("logout").click()
    expect(page.get_by_test_id("login")).to_be_visible()
    page.reload()
    expect(page.get_by_test_id("login")).to_be_visible()
    run.close()


def quick(page: Page, tile: str) -> None:
    page.get_by_test_id(f"tile-{tile}").click()


def field(page: Page, key: str) -> Any:
    return page.locator(f"[data-setting={key}] .row-control .control").first


def set_value(page: Page, key: str, value: str) -> None:
    field(page, key).fill(value)
    field(page, key).press("Enter")


def main_flow(browser: Browser, size: str, lang: str) -> None:
    run = Run(browser, f"{size}-{lang}", size, LOCALES[lang], APP_URL)
    page = run.open()
    expect(page.locator("html")).to_have_attribute("lang", lang)
    expect(page.get_by_test_id("tile-layer_height")).to_be_visible()
    run.audit("01-empty")

    run.upload()
    page.wait_for_timeout(600)
    colours = page.evaluate(CANVAS_COLOURS, ".plate")
    assert colours > 4, f"plate viewer looks blank ({colours})"
    run.audit("02-plate")

    # A quick setting: changed mark, change count, the plate arranged again (D27).
    quick(page, "brim")
    with page.expect_response(
        lambda r: r.url.endswith("/config") and r.request.method == "PUT"
    ) as put:
        set_value(page, "brim_width", "5")
    assert put.value.status == 202, put.value.status
    run.audit("03-quick-brim")
    page.locator(".quick-panel .panel-head button").click()
    expect(page.get_by_test_id("tile-brim")).to_have_class("tile changed")
    quick(page, "temperatures")
    run.audit("04-quick-temperatures")
    page.locator(".quick-panel .panel-head button").click()
    if run.phone:
        page.locator("#sheet-tab-presets").click()
        run.audit("05-sheet-presets")
        page.locator("#sheet-tab-objects").click()
        run.audit("06-sheet-objects")
        page.locator("#sheet-tab-quick").click()

    # The settings screen: a confirmation, an invalid value, a greyed field, search.
    page.get_by_test_id("all-settings").click()
    run.audit("07-settings-simple")
    page.locator("[data-setting=spiral_vase] .toggle").click()
    expect(page.locator("dialog[open]")).to_be_visible()
    run.audit("08-dialog")
    page.locator("dialog[open] .button:not(.primary)").click()
    expect(page.locator("dialog[open]")).to_have_count(0)
    expect(page.locator("[data-setting=spiral_vase] .toggle")).to_have_attribute(
        "aria-pressed", "false"
    )
    set_value(page, "perimeters", "abc")
    expect(page.locator("[data-setting=perimeters] .error-text")).to_be_visible()
    expect(page.get_by_test_id("slice")).to_be_disabled()
    assert field(page, "perimeters").input_value() == "abc", "invalid text must stay (D47)"
    run.audit("09-invalid")
    if run.phone:
        # The reason Slice is blocked has its own line: it must not squeeze the buttons.
        box = page.evaluate(
            "() => { const r = (s) => document.querySelector(s).getBoundingClientRect();"
            " return { gap: r('[data-testid=slice]').top - r('[data-testid=fix-errors]').bottom,"
            " height: r('[data-testid=slice]').height }; }"
        )
        assert box["gap"] >= 0 and box["height"] <= 64, f"bottom bar is squeezed {box}"
    set_value(page, "perimeters", "3")
    expect(page.locator("[data-setting=perimeters] .error-text")).to_have_count(0)

    page.locator(".accent-segment button").nth(1).click()
    page.locator(".page-nav button").nth(1).click()  # Infill
    expect(page.locator("[data-setting=ironing_type] .control")).to_be_disabled()
    expect(page.locator("[data-setting=ironing_type] .row-notes")).not_to_be_empty()
    run.audit("10-advanced-infill")
    for tab, label in ((1, "11-filament"), (2, "12-printer")):
        page.locator(".tab").nth(tab).click()
        run.audit(label)
    expect(page.get_by_test_id("printer-warning")).to_be_visible()
    page.locator("input.search").fill("layer_height")
    expect(page.locator("[data-setting=layer_height]")).to_be_visible()
    run.audit("13-search")
    page.locator("input.search").fill("")
    page.get_by_test_id("only-changed").click()
    expect(page.locator("[data-setting=brim_width]")).to_be_visible()
    run.audit("14-only-changed")
    page.go_back()  # the browser's back button leaves the settings screen
    expect(page.get_by_test_id("tile-layer_height")).to_be_visible()

    run.slice()
    page.wait_for_timeout(800)
    colours = page.evaluate(CANVAS_COLOURS, ".layers")
    assert colours > 8, f"layer viewer looks blank ({colours})"
    expect(page.get_by_test_id("estimate")).to_be_visible()
    run.audit("15-preview")
    total = int(page.get_by_test_id("layer").get_attribute("max") or "1")
    page.get_by_test_id("layer").fill(str(max(1, total // 2)))
    expect(page.locator(".layer-label")).to_contain_text(f"{max(1, total // 2)}/{total}")
    run.shot("16-layer-middle")

    # Settings opened from the preview: "back to the plate" leaves both entries, not just one.
    page.get_by_test_id("all-settings").click()
    expect(page.get_by_test_id("only-changed")).to_be_visible()
    page.locator(".settings .top .button").first.click()
    expect(page.get_by_test_id("tile-layer_height")).to_be_visible()
    assert page.evaluate("() => location.hash") == "", "back to the plate landed on the preview"
    page.go_forward()
    expect(page.get_by_test_id("layer")).to_be_visible(timeout=SLOW)

    # Printing always asks first.
    page.request.post(f"{MOONRAKER_URL}/_reset")
    page.get_by_test_id("upload-print").click()
    expect(page.locator("dialog[open]")).to_be_visible()
    run.audit("17-confirm-print")
    page.locator("dialog[open] .button:not(.primary)").click()
    assert page.request.get(f"{MOONRAKER_URL}/_received").json() in ([], {"files": []}), (
        "cancel must not send"
    )
    page.get_by_test_id("upload-print").click()
    page.locator("dialog[open] .button.primary").click()
    expect(page.locator(".card.ok")).to_be_visible()
    received = json.dumps(page.request.get(f"{MOONRAKER_URL}/_received").json())
    assert ".gcode" in received, received
    run.audit("18-sent")
    with page.expect_download() as download:
        page.get_by_test_id("download").click()
    assert download.value.suggested_filename.endswith(".gcode")

    page.reload()
    expect(page.get_by_test_id("layer")).to_be_visible(timeout=SLOW)
    run.shot("19-resumed")
    run.close()


def refused_slice(browser: Browser, size: str) -> None:
    run = Run(browser, f"{size}-refused", size, "en-US", APP_URL)
    page = run.open()
    run.upload()
    quick(page, "layer_height")
    set_value(page, "layer_height", "0.5")
    page.locator(".quick-panel .panel-head button").click()
    expect(page.get_by_test_id("slice")).to_be_enabled(timeout=SLOW)
    page.wait_for_timeout(1500)
    expect(page.get_by_test_id("slice")).to_be_enabled(timeout=SLOW)
    page.get_by_test_id("slice").click()
    card = page.locator(".card.error")
    expect(card).to_be_visible(timeout=SLOW)
    expect(card).to_contain_text("PrusaSlicer says")
    run.audit("slice-refused")
    # Fixing the value arranges again and clears the card.
    quick(page, "layer_height")
    set_value(page, "layer_height", "0.2")
    page.locator(".quick-panel .panel-head button").click()
    expect(page.locator(".card.error")).to_have_count(0, timeout=SLOW)
    expect(page.get_by_test_id("slice")).to_be_enabled(timeout=SLOW)
    run.close()


def without_webgl(playwright: Any) -> None:
    browser = playwright.chromium.launch(args=["--disable-3d-apis"])
    run = Run(browser, "no-webgl", "mobile-390", "en-US", APP_URL)
    page = run.open()
    page.get_by_test_id("files").first.set_input_files(MODELS[:1])
    expect(page.locator(".plate-note")).to_contain_text("WebGL", timeout=SLOW)
    run.audit("plate")
    expect(page.get_by_test_id("slice")).to_be_enabled(timeout=SLOW)
    page.get_by_test_id("slice").click()
    expect(page.get_by_test_id("send")).to_be_visible(timeout=SLOW)
    expect(page.locator(".plate-note")).to_contain_text("WebGL")
    run.audit("preview")
    run.close()
    browser.close()


def small_screens(browser: Browser, size: str) -> None:
    """The narrowest phone and a tablet, in Italian (the longest texts): no clipping."""
    run = Run(browser, f"{size}-it", size, "it-IT", APP_URL)
    page = run.open()
    run.upload()
    run.audit("prepare")
    page.get_by_test_id("all-settings").click()
    run.audit("settings")
    cut = page.evaluate(
        "() => { const h = document.querySelector('.settings .top h1');"
        " return h.scrollWidth - h.clientWidth; }"
    )
    assert cut <= 0, f"the settings title is cut by {cut} px"
    page.locator(".accent-segment button").nth(1).click()
    page.locator(".tab").nth(0).click()
    for index in (1, 4):
        page.locator(".page-nav button").nth(index).click()
        run.audit(f"advanced-{index}")
    if size.startswith("tablet"):
        # The title, the search and "Only changed" share one line.
        rows = page.evaluate(
            "() => [...document.querySelectorAll('.settings-head > *')]"
            ".map((n) => { const r = n.getBoundingClientRect();"
            " return Math.round(r.top + r.height / 2); })"
        )
        assert max(rows) - min(rows) <= 4, f"the settings head wraps {rows}"
        room = page.evaluate(
            "() => { const h = document.querySelector('.settings-head h1');"
            " const s = document.querySelector('.settings-head .search');"
            " const gap = s.getBoundingClientRect().left - h.getBoundingClientRect().right;"
            " return [h.clientWidth, gap, s.clientWidth]; }"
        )
        assert room[0] >= 60 and room[1] >= 0 and room[2] >= 100, f"head is squeezed {room}"
        # The label column must not run into the next one.
        clipped = page.evaluate(
            "() => [...document.querySelectorAll('.row-name')].filter((n) => "
            "n.scrollWidth > n.clientWidth + 1).map((n) => n.parentElement.dataset.setting + ' ' "
            "+ n.scrollWidth + '>' + n.clientWidth)"
        )
        assert not clipped, f"labels clipped: {clipped}"
    run.close()


def keyboard_only(browser: Browser) -> None:
    run = Run(browser, "keyboard", "desktop-1440", "en-US", APP_URL)
    page = run.open()

    def tab_to(selector: str, limit: int = 200) -> None:
        for _ in range(limit):
            if page.evaluate("(s) => document.activeElement?.matches(s) ?? false", selector):
                return
            page.keyboard.press("Tab")
        raise AssertionError(f"Tab never reached {selector}")

    expect(page.locator(".plate-empty .button")).to_be_enabled()  # the presets are loaded
    tab_to(".plate-empty .button")
    # Enter on the focused button must open the file chooser: the click reaches the file input.
    # (Playwright's chooser event is unreliable for a hidden input in headless Chromium.)
    page.evaluate(
        "() => { window.__picked = 0; document.activeElement.nextElementSibling"
        ".addEventListener('click', () => { window.__picked += 1; }); }"
    )
    page.keyboard.press("Enter")
    assert page.evaluate("() => window.__picked") == 1, "Enter did not open the file chooser"
    page.get_by_test_id("files").first.set_input_files(MODELS[:1])
    expect(page.locator(".plate-chip")).to_be_visible(timeout=SLOW)
    tab_to("[data-testid=tile-supports]")
    page.keyboard.press("Enter")
    tab_to("[data-setting=support_material] .toggle")
    page.keyboard.press("Space")
    expect(page.locator("[data-setting=support_material] .toggle")).to_have_attribute(
        "aria-pressed", "true"
    )
    if page.locator("dialog[open]").count():
        page.keyboard.press("Escape")
        expect(page.locator("dialog[open]")).to_have_count(0)
    expect(page.get_by_test_id("slice")).to_be_enabled(timeout=SLOW)
    page.wait_for_timeout(1500)
    expect(page.get_by_test_id("slice")).to_be_enabled(timeout=SLOW)
    tab_to("[data-testid=slice]")
    page.keyboard.press("Enter")
    expect(page.get_by_test_id("layer")).to_be_visible(timeout=SLOW)
    tab_to("[data-testid=layer]")
    before = page.get_by_test_id("layer").input_value()
    page.keyboard.press("ArrowDown")
    assert page.get_by_test_id("layer").input_value() != before
    run.close()


def no_printer(browser: Browser) -> None:
    run = Run(browser, "no-printer", "mobile-390", "en-US", NOPRINTER_URL)
    page = run.open()
    expect(page.get_by_test_id("warnings")).to_be_visible()
    run.audit("warnings")
    if page.get_by_test_id("files").count():
        run.upload()
        run.slice()
        expect(page.get_by_test_id("upload-print")).to_be_disabled()
        expect(page.get_by_test_id("upload")).to_be_disabled()
        run.audit("preview")
    run.close()


def service_worker(playwright: Any) -> None:
    """Plain HTTP: no service worker, the page works. Secure context: it registers (D45)."""
    browser = playwright.chromium.launch(args=CHROMIUM)
    page = browser.new_page()
    page.goto(APP_URL)
    login(page)
    expect(page.get_by_test_id("all-settings")).to_be_visible()
    page.wait_for_timeout(1500)
    state = page.evaluate(
        "async () => [window.isSecureContext, 'serviceWorker' in navigator"
        " ? (await navigator.serviceWorker.getRegistrations()).length : 0]"
    )
    assert state == [False, 0], f"plain HTTP: {state}"
    browser.close()

    # "localhost" is a secure context whatever it resolves to: map it to the app container.
    host = APP_URL.split("//")[1].split(":")[0]
    port = APP_URL.rsplit(":", 1)[1]
    secure = playwright.chromium.launch(
        args=[*CHROMIUM, f"--host-resolver-rules=MAP localhost {host}"]
    )
    context = secure.new_context()
    page = context.new_page()
    page.goto(f"http://localhost:{port}")
    expect(page.get_by_test_id("http-warning")).to_have_count(0)  # a secure context (D53)
    login(page)
    page.evaluate("async () => { await navigator.serviceWorker.ready; }")
    page.reload()
    expect(page.get_by_test_id("all-settings")).to_be_visible()
    assert page.evaluate("() => Boolean(navigator.serviceWorker.controller)")
    kind = page.evaluate(
        "async () => (await fetch('manifest.webmanifest')).headers.get('content-type')"
    )
    assert kind == "application/manifest+json", kind
    names = page.evaluate("async () => await caches.keys()")
    # One cache, named after this build (D55, S15).
    assert len(names) == 1 and re.fullmatch(r"pocketslicer-[0-9a-f]{16}", names[0]), names
    cached = page.evaluate(
        "async (name) => (await (await caches.open(name)).keys()).map((r) => r.url)", names[0]
    )
    assert cached and not any("/api/" in url for url in cached), cached
    # A visit to another file of the app must not replace the cached shell.
    page.goto(f"http://localhost:{port}/icon.svg")
    context.set_offline(True)
    page.goto(f"http://localhost:{port}/")
    expect(page.locator("header.top")).to_be_visible()
    assert page.evaluate("() => document.contentType") == "text/html"
    expect(page.get_by_test_id("all-settings")).to_be_visible()
    context.set_offline(False)
    secure.close()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=CHROMIUM)
        for size in MAIN:
            for lang in LOCALES:
                check(f"flow {size} {lang}", partial(main_flow, browser, size, lang))
        for size in MAIN:
            check(f"engine refusal {size}", partial(refused_slice, browser, size))
        for size in ("mobile-360", "tablet-1024"):
            check(f"layout {size}", partial(small_screens, browser, size))
        for size in MAIN:
            for lang in LOCALES:
                check(f"login {size} {lang}", partial(login_screens, browser, size, lang))
        check("session expiry", lambda: session_expiry(browser))
        check("keyboard only", lambda: keyboard_only(browser))
        check("no printer", lambda: no_printer(browser))
        browser.close()
        check("no WebGL", lambda: without_webgl(p))
        check("service worker", lambda: service_worker(p))
    for name in passed:
        print("PASS", name)
    for failure in failures:
        print("FAIL", failure)
    print(f"{len(passed)} passed, {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
