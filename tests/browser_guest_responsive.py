"""Offline guest layout regression: build real assets and exercise seven Chromium viewports.

Run: OXYGEN_TEST_CHROMIUM=/path/to/chromium python tests/browser_guest_responsive.py
With Playwright's own Chromium installed, omit OXYGEN_TEST_CHROMIUM.
No live server, accounts, providers, network traffic or physical devices.
"""
from pathlib import Path
import mimetypes
import json
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HOST = "https://oxygen.test"
MATRIX = [(320, 568, True), (390, 844, True), (667, 375, True),
          (768, 1024, True), (1024, 768, True), (1280, 720, False), (1366, 850, False), (1363, 936, False)]


def report_geometry(page, label, selector):
    details = page.locator(selector).evaluate_all("""nodes => nodes.filter(n=>n.getClientRects().length).map(n=>{
      const r=n.getBoundingClientRect(), s=getComputedStyle(n);
      return {label:n.getAttribute('aria-label')||n.textContent.trim(), x:Math.round(r.x*10)/10,
      y:Math.round(r.y*10)/10, width:Math.round(r.width*10)/10,height:Math.round(r.height*10)/10,
      font:s.fontSize, line:s.lineHeight, radius:s.borderRadius, weight:s.fontWeight};
    })""")
    print("GEOMETRY "+label+" "+json.dumps(details,ensure_ascii=False),flush=True)


def run():
    expect.set_options(timeout=15000)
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
                expect(page.locator(".top-start .compact-brand")).to_be_hidden()
                expect(rail).to_have_accessible_name("Open sidebar")
                expect(sidebar).to_have_js_property("inert", True)
                expect(page.locator(".sidebar-frame")).to_have_css("width", "55px")
                for item in [rail, *page.locator("#rail-shortcuts .nav-item").all()]:
                    box = item.bounding_box()
                    assert box and box["width"] == 43 and box["height"] == 36, box
                if width == 1363:
                    report_geometry(page,"1363x936 collapsed rail", "#collapsed-rail,#rail-open,#rail-shortcuts .nav-item")
                    if os.getenv("OXYGEN_GUEST_SIDEBAR_CAPTURE"):
                        page.screenshot(path=str(Path(os.environ["OXYGEN_GUEST_SIDEBAR_CAPTURE"])/"guest-rail-1363.png"))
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

            # The active guest starter is a real action, not muted supporting copy.
            assert page.locator("#starter").evaluate("e=>getComputedStyle(e).color===getComputedStyle(e.closest('#chat')).color")
            field = page.locator("#prompt")
            expect(field).to_have_attribute("placeholder","Ask ChatTPG")
            if wide: expect(field).to_have_css("font-size","17px")
            field.fill("Keep this local draft")
            expect(field).to_have_css("outline-style", "none")
            expect(field).to_have_css("background-color", "rgba(0, 0, 0, 0)")
            # The guest tool panel anchors to Add without covering the whole composer. It must remain inside the actual stage
            # and preserve the user's draft and keyboard path at every width.
            plus = page.locator("#more")
            plus.click()
            expect(plus).to_have_attribute("aria-expanded", "true")
            menu = page.locator("#tools-menu")
            expect(menu).to_be_visible()
            panel = menu.bounding_box()
            composer = page.locator("#composer").bounding_box()
            stage = page.locator("#stage").bounding_box()
            assert panel and composer and stage
            assert panel["width"] <= 237 and panel["width"] < composer["width"], (width,panel,composer)
            anchor=plus.bounding_box()
            assert abs(panel["x"]-anchor["x"])<=2, (width,panel,anchor)
            assert panel["y"] >= stage["y"] - 1
            assert panel["y"]+panel["height"] <= min(height,stage["y"]+stage["height"])+1
            expect(page.locator("#attach")).to_be_focused()
            expect(page.locator("#attach")).to_have_accessible_name("Add photos")
            expect(page.locator("#attach")).to_have_accessible_description("Choose an image on this device")
            expect(page.locator("#search-mode")).to_have_accessible_description("No live search in this build")
            page.keyboard.press("ArrowDown")
            expect(page.locator("#guest-file-pick")).to_be_focused()
            page.keyboard.press("End")
            focused_in_menu = menu.evaluate("""e => {
              const r=document.activeElement.getBoundingClientRect(), m=e.getBoundingClientRect();
              return e.contains(document.activeElement) && r.top >= m.top-1 && r.bottom <= m.bottom+1;
            }""")
            assert focused_in_menu, "End must scroll the last menu item into view"
            if os.getenv("OXYGEN_GUEST_SIDEBAR_CAPTURE") and width in {320,390,1363}:
                page.screenshot(path=str(Path(os.environ["OXYGEN_GUEST_SIDEBAR_CAPTURE"])/f"guest-composer-plus-{width}.png"))
            page.keyboard.press("Escape")
            expect(plus).to_have_attribute("aria-expanded", "false")
            if width < 768:
                opener.click()
                expect(close).to_be_focused()
                expect(page.locator("#stage")).to_have_js_property("inert", True)
                expect(page.locator("#dismiss-sidebar")).to_be_visible()
                expect(sidebar.locator("#iphone-sidebar-search")).to_be_hidden()
                if width <= 420:
                    if page.locator("body").get_attribute("data-guest-auth") == "signup":
                        expect(sidebar.locator("#mobile-home-signup")).to_be_visible()
                    else:
                        expect(sidebar.locator("#mobile-home-signup")).to_be_hidden()
                assert abs(sidebar.bounding_box()["width"] - min(310, width*.82)) <= 1
                for item in sidebar.locator('nav[aria-label="ChatTPG"] .nav-item').all():
                    assert item.bounding_box()["height"] >= 44
                    expect(item).to_have_css("font-size", "15px")
                expect(sidebar.locator(".sidebar-account h2")).to_have_text("Keep your conversations")
                expect(sidebar.locator(".sidebar-account h2")).to_be_visible()
                expect(sidebar.locator(".sidebar-account p")).to_contain_text("Log in to save and revisit chats")
                expect(sidebar.locator(".sidebar-account p")).to_be_visible()
                invitation=sidebar.locator(".sidebar-account")
                assert invitation.evaluate("e=>{const h=e.querySelector('h2').getBoundingClientRect(),p=e.querySelector('p').getBoundingClientRect(),b=e.querySelector('a.pill').getBoundingClientRect(),r=e.getBoundingClientRect();return h.bottom<=p.top+1 && p.bottom<=b.top+1 && h.right<=r.right+1 && p.right<=r.right+1}")
                expect(sidebar.locator(".sidebar-account .pill").first).to_be_visible()
                expect(sidebar.locator(".sidebar-account .pill").first).to_have_attribute("href", "/auth/firebase/login")
                if width==390:
                    report_geometry(page,"390x844 drawer","#sidebar,#sidebar .sidebar-head,#sidebar .brand,#iphone-sidebar-search,#close-sidebar,#sidebar nav[aria-label='ChatTPG'] .nav-item,#sidebar .sidebar-account .pill")
                if os.getenv("OXYGEN_GUEST_SIDEBAR_CAPTURE") and width==390:
                    page.screenshot(path=str(Path(os.environ["OXYGEN_GUEST_SIDEBAR_CAPTURE"])/"guest-drawer-390.png"))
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
                if wide:
                    c=close.bounding_box();assert min(c["height"],c["width"])>=44,c
                    expect(sidebar.locator("nav .nav-item").first).to_have_css("border-radius","10px")
                expect(rail).to_be_hidden()
                expect(sidebar.locator(".brand")).to_be_visible()
                expect(sidebar.locator(".brand")).to_contain_text("ChatTPG")
                for item in sidebar.locator('nav[aria-label="ChatTPG"] .nav-item').all():
                    box=item.bounding_box()
                    assert box and box["height"] >= (44 if touch else 36)
                    expect(item).to_have_css("font-size", "14px")
                expect(sidebar.locator(".sidebar-account h2")).to_have_text("Keep your conversations")
                expect(sidebar.locator(".sidebar-account h2")).to_be_visible()
                expect(sidebar.locator(".sidebar-account p")).to_contain_text("Log in to save and revisit chats")
                expect(sidebar.locator(".sidebar-account p")).to_be_visible()
                invitation=sidebar.locator(".sidebar-account")
                assert invitation.evaluate("e=>{const h=e.querySelector('h2').getBoundingClientRect(),p=e.querySelector('p').getBoundingClientRect(),b=e.querySelector('a.pill').getBoundingClientRect(),r=e.getBoundingClientRect();return h.bottom<=p.top+1 && p.bottom<=b.top+1 && h.right<=r.right+1 && p.right<=r.right+1}")
                if width==1363:
                    report_geometry(page,"1363x936 expanded sidebar","#sidebar,#sidebar .sidebar-head,#sidebar .brand,#close-sidebar,#sidebar nav[aria-label='ChatTPG'] .nav-item,#sidebar .sidebar-account .pill")
                if os.getenv("OXYGEN_GUEST_SIDEBAR_CAPTURE") and width==1363:
                    page.screenshot(path=str(Path(os.environ["OXYGEN_GUEST_SIDEBAR_CAPTURE"])/"guest-drawer-desktop.png"))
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
