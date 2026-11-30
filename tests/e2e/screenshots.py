"""Screenshots of the prototype UI at 390 and 1440 px, in English and Italian.

Runs inside the Playwright container of tests/e2e/compose.e2e.yaml (profile "screens"):
it opens the page, slices the invented cube and saves the result screen to /e2e/out/.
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
                page.screenshot(path=OUT / f"{size_name}-{lang}-start.png", full_page=True)
                page.select_option("#profile", "printer-invented.ini")
                page.set_input_files("#files", "/fixtures/cube-20mm-invented.stl")
                page.click("#slice")
                expect(page.locator("#actions")).to_be_visible(timeout=120_000)
                page.screenshot(path=OUT / f"{size_name}-{lang}-done.png", full_page=True)
                page.close()
        browser.close()
    print("screenshots:", sorted(f.name for f in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
