"""Screenshots of the prototype UI at 390 and 1440 px, in English and Italian.

Runs inside the Playwright container of tests/e2e/compose.e2e.yaml (profile "screens"):
it opens the page, changes one parameter (P4), slices the invented cube and saves the start,
refused-value and result screens to /e2e/out/.
"""

from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

APP_URL = os.environ.get("APP_URL", "http://app:8080")
OUT = Path("/e2e/out")
SIZES = {"mobile-390": (390, 844), "desktop-1440": (1440, 900)}
LOCALES = {"en": "en-US", "it": "it-IT"}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for size_name, (width, height) in SIZES.items():
            for lang, locale in LOCALES.items():
                page = browser.new_page(
                    viewport={"width": width, "height": height},
                    locale=locale,
                    device_scale_factor=2,
                )
                page.goto(APP_URL)
                expect(page.locator("#slice")).to_have_text(
                    "Slice" if lang == "en" else "Esegui lo slicing"
                )
                # Slice is enabled only once the preset values are loaded. (A <fieldset disabled>
                # counts as enabled for Playwright, so it cannot be the wait.)
                expect(page.locator("#slice")).to_be_enabled(timeout=30_000)
                expect(page.locator("#param-layer_height")).to_be_enabled()
                page.screenshot(path=OUT / f"{size_name}-{lang}-start.png", full_page=True)
                page.set_input_files("#files", "/fixtures/cube-20mm-invented.stl")
                # A value the backend refuses (above the schema maximum), then a valid one.
                page.fill("#param-brim_width", "500")
                page.click("#slice")
                expect(page.locator("#form-error")).to_be_visible(timeout=30_000)
                page.screenshot(path=OUT / f"{size_name}-{lang}-refused.png", full_page=True)
                page.fill("#param-brim_width", "5")
                page.fill("#param-layer_height", "0.15")
                expect(page.locator("#param-layer_height-changed")).to_be_visible()
                page.click("#slice")
                expect(page.locator("#actions")).to_be_visible(timeout=120_000)
                page.screenshot(path=OUT / f"{size_name}-{lang}-done.png", full_page=True)
                page.close()
        browser.close()
    print("screenshots:", sorted(f.name for f in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
