"""Built signed-out catalog: supported search vs recorded names, with ZERO external traffic."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.guest_static import GuestStatic

APP = "https://oxygen.test/oxygen-app/"
TRELLO = "plugin_asdk_app_6a20b18a639081918c1b438f8381b27e"
EARLY = "test-only-early-partial"
TWIN = "test-only-duplicate-id-distinct"
LATE = "test-only-late-partial"


def run():
    with TemporaryDirectory() as tmpname, sync_playwright() as pw:
        tmp = Path(tmpname)
        for folder in ["guest/public-preview", "guest/before-login", "guest/oxygen-private-preview/ui", "scripts"]:
            shutil.copytree(ROOT / folder, tmp / folder)
        # Synthetic fixtures touch only a disposable build. Use distinct IDs, even when names collide.
        catalog_path = tmp / "guest/before-login/data/plugin-catalog.js"
        prefix, value = catalog_path.read_text().split("const referenceManifest = ", 1)
        manifest = json.loads(value.strip().removesuffix(";"))
        manifest["records"].insert(0, {"id": EARLY, "name": "Before Trello"})
        manifest["records"] += [{"id": TWIN, "name": "TREＬＬO"}, {"id": LATE, "name": "Trello Extra"}]
        manifest["exactQueries"]["snapshot probe"] = [LATE, TWIN, EARLY]
        catalog_path.write_text(prefix + "const referenceManifest = " + json.dumps(manifest) + ";\n")
        subprocess.run(["node", str(tmp / "scripts/build_unified_guest.mjs"), str(tmp)], check=True,
                       env={**os.environ, "OXYGEN_PUBLIC_GUEST_FILES": "bounded"})
        guest = GuestStatic(tmp / "public-preview-dist")

        browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width in [1366, 390]:
            ctx = browser.new_context(viewport={"width": width, "height": 850}, is_mobile=width < 600,
                                      has_touch=width < 600, service_workers="block", reduced_motion="reduce")
            traffic, errors = [], []

            def route(r):
                u = urlsplit(r.request.url)
                if u.netloc == "oxygen.test" and r.request.method == "GET" and u.path.startswith("/oxygen-app/") and not u.query:
                    key = u.path.removeprefix("/oxygen-app/") or "index.html"
                    if key in guest.assets:
                        mime, body = guest.assets[key]
                        return r.fulfill(content_type=mime, body=body)
                traffic.append((r.request.method, r.request.url))
                r.abort()

            ctx.route("**/*", route)
            page = ctx.new_page()
            page.set_default_timeout(5000); page.set_default_navigation_timeout(30000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            start = APP + "#?panel=plugins&category=all"
            page.goto(start)
            scope = page.locator("#guest-plugin-search")
            expect(scope).to_have_accessible_name("Search ChatTPG tools")
            scope.fill("Drive")
            expect(page.locator("#guest-plugin-results")).to_contain_text("Google Drive")
            scope.fill("Trello")
            other = page.get_by_role("link", name="Search the recorded plugin catalog instead")
            expect(other).to_be_visible()
            expect(page.locator("#guest-plugin-results [data-tool]")).to_have_count(0)
            assert page.url == start
            q = parse_qs(urlsplit(other.get_attribute("href")).fragment.removeprefix("?"))
            assert q == {"panel": ["plugins"], "category": ["ref:all"], "q": ["Trello"]}
            other.click()
            cards = page.locator("#reference-results .directory-card")
            expect(cards).to_have_count(4)
            assert cards.evaluate_all("e=>e.map(x=>x.dataset.tool)") == [TRELLO, TWIN, EARLY, LATE]
            publisher = page.locator(f'[data-tool="{TRELLO}"]').locator("..")
            expect(publisher).to_contain_text("Not a ChatTPG integration")
            expect(publisher.locator(".publisher-website")).to_have_attribute("href", "https://trello.com/")
            expect(publisher.locator(".reference-entry-connect")).to_have_count(0)
            twin = page.locator(f'[data-tool="{TWIN}"]').locator("..")
            expect(twin.locator(".publisher-website")).to_have_count(0)
            expect(twin.locator("[data-logo-status]")).to_have_attribute("data-logo-status", "placeholder")
            page.locator(f'[data-tool="{TRELLO}"]').click()
            expect(page.locator("#panel")).to_contain_text("Publisher listing")
            expect(page.locator("#plugin-detail-connect")).to_have_count(0)
            page.locator(".plugin-detail-back").click()
            expect(page.locator(f'[data-tool="{TRELLO}"]')).to_be_focused()
            page.go_back()
            expect(scope).to_have_value("Trello")
            scope.fill("not-a-plugin & ? / 測試")
            special = parse_qs(urlsplit(other.get_attribute("href")).fragment.removeprefix("?"))
            assert special["q"] == ["not-a-plugin & ? / 測試"]
            page.goto(APP + "#?" + urlencode({"panel": "plugins", "category": "ref:all", "q": "snapshot probe"}))
            expect(cards).to_have_count(3)
            assert cards.evaluate_all("e=>e.map(x=>x.dataset.tool)") == [LATE, TWIN, EARLY]
            page.goto(APP + "#?panel=plugins&category=workspace")
            expect(scope).to_have_accessible_name("Search ChatTPG workspace tools")
            scope.fill("Trello")
            expect(other).to_be_visible()
            expect(page.locator("#guest-plugin-results [data-tool]")).to_have_count(0)
            assert not errors and not traffic, (errors, traffic)
            print(f"PASS width={width}: scoped local search, explicit catalog fallback, retained query, ID-safe ranking and publisher boundary")
            ctx.close()
        browser.close()


if __name__ == "__main__":
    run()
