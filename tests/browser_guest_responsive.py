"""Offline guest layout regression: build real assets and exercise seven Chromium viewports.

Run: OXYGEN_TEST_CHROMIUM=/path/to/chromium python tests/browser_guest_responsive.py
With Playwright's own Chromium installed, omit OXYGEN_TEST_CHROMIUM.
No live server, accounts, providers, network traffic or physical devices.
"""
from pathlib import Path
import mimetypes
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HOST = "https://oxygen.test"
MATRIX = [(320, 568, True), (390, 844, True), (667, 375, True),
          (768, 1024, True), (1024, 768, True), (1280, 720, False), (1366, 850, False)]


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        work = Path(tmp)
        for directory in ("guest/public-preview", "guest/before-login", "guest/oxygen-private-preview/ui", "scripts"):
            shutil.copytree(ROOT / directory, work / directory)
        subprocess.run(["node", str(work / "scripts/build_unified_guest.mjs"), str(work)], check=True)
        dist = work / "public-preview-dist/oxygen-app"

        other_hosts = set()

        def static_request(route):
            url = urlsplit(route.request.url)
            if url.netloc != "oxygen.test":
                other_hosts.add(url.hostname)
            file = (dist / url.path.lstrip("/")).resolve()
            if url.netloc == "oxygen.test" and file.is_relative_to(dist) and file.is_file():
                route.fulfill(path=str(file), content_type=mimetypes.guess_type(file)[0] or "application/octet-stream")
            else:
                route.abort()

        browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),
                                     args=["--disable-dev-shm-usage"])
        for width, height, touch in MATRIX:
            context = browser.new_context(viewport={"width": width, "height": height},
                                          is_mobile=touch, has_touch=touch, reduced_motion="reduce")
            context.route("**/*", static_request)
            page = context.new_page()
            page_errors = []
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.goto(HOST + "/index.html", wait_until="load")
            rail, close, opener, sidebar = [page.locator("#" + id_) for id_ in
                                           ("rail-open", "close-sidebar", "open-sidebar", "sidebar")]
            wide = width > 1024 and not touch
            if wide:
                expect(rail).to_be_visible()
                expect(page.locator(".top-start .compact-brand")).to_be_visible()
                expect(sidebar).to_have_js_property("inert", True)
                expect(page.locator(".sidebar-frame")).to_have_css("width", "55px")
            elif width >= 768:
                expect(close).to_be_visible()
                expect(rail).to_be_hidden()
                expect(sidebar).to_have_js_property("inert", False)
            else:
                expect(opener).to_be_visible()
                expect(sidebar).to_be_hidden()
                expect(opener).to_have_attribute("aria-expanded", "false")

            composer = page.locator("#composer").bounding_box()
            stage = page.locator("#stage").bounding_box()
            assert composer and stage
            assert abs(composer["x"] + composer["width"] / 2 - stage["x"] - stage["width"] / 2) <= 1
            if wide:
                assert abs(composer["width"]-768) <= 1 and abs(composer["height"]-52) <= 1, composer
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            for id_ in ("more", "prompt", "dictate"):
                box = page.locator("#" + id_).bounding_box()
                assert box and box["width"] > 0 and 0 <= box["x"] <= width-box["width"]+.5, id_

            field = page.locator("#prompt")
            field.fill("Keep this local draft")
            plus = page.locator("#more")
            plus.click()
            expect(plus).to_have_attribute("aria-expanded", "true")
            page.keyboard.press("Escape")
            expect(plus).to_have_attribute("aria-expanded", "false")
            if width < 768:
                opener.click()
                expect(close).to_be_focused()
                expect(page.locator("#stage")).to_have_js_property("inert", True)
                expect(page.locator("#dismiss-sidebar")).to_be_visible()
                page.keyboard.press("Escape")
                expect(opener).to_be_focused()
                expect(page.locator("#stage")).to_have_js_property("inert", False)
            else:
                if wide:
                    rail.focus()
                    page.keyboard.press("Enter")
                    expect(close).to_be_focused()
                close.click()
                expect(rail).to_be_focused()
                page.keyboard.press("Enter")
                expect(close).to_be_focused()
                expect(rail).to_be_hidden()
            expect(field).to_have_value("Keep this local draft")
            if wide:
                # A manual choice wins when desktop/tablet disagree on the default.
                close.click()
                page.set_viewport_size({"width": 900, "height": 900})
                expect(rail).to_be_visible()
                rail.press("Enter")
                expect(close).to_be_focused()
                page.set_viewport_size({"width": width, "height": height})
                expect(close).to_be_visible()
                # Explicit opening on desktop survives mobile drawer changes and reload.
                page.set_viewport_size({"width": 390, "height": 844})
                expect(opener).to_be_visible()
                opener.click()
                page.keyboard.press("Escape")
                expect(opener).to_be_focused()
                page.set_viewport_size({"width": width, "height": height})
                expect(close).to_be_visible()
                expect(close).to_be_focused()
                expect(field).to_have_value("Keep this local draft")
                page.reload()
                expect(close).to_be_visible()
                close.click()
                page.reload()
                expect(rail).to_be_visible()
            assert not page_errors, page_errors
            context.close()
            print(f"PASS {width}x{height} {'touch' if touch else 'desktop'}")
        browser.close()
        assert not other_hosts, other_hosts


if __name__ == "__main__":
    run()
