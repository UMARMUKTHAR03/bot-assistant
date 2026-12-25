"""Exercise the built public entry and real auth-art handler in a temporary HTTPS app.
Synthetic public config only. No credentials, identity SDK or provider requests.
"""
import io
import json
import os
import ssl
import subprocess
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from urllib.parse import urlsplit

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from app import Handler, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.guest_static import GuestStatic
from backend.unified_entry import UnifiedEntry, auth_art_pages

ROOT = Path(__file__).resolve().parents[1]
ART = "/auth/firebase/art/google-g.png"


def run():
    with TemporaryDirectory() as work:
        tmp = Path(work)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-keyout", str(tmp/"tls.key"), "-out", str(tmp/"tls.crt")],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(tmp/"tls.crt", tmp/"tls.key")
        requested, release = Event(), Event()

        class AppHandler(Handler):
            def do_GET(self):
                if self.path == ART:
                    requested.set()
                    if not release.wait(20):
                        self.send_error(503)
                        return
                super().do_GET()

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(AppHandler, chat=None, transcriber=None))
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.accounts = Accounts(tmp/"data", lambda _: None)
        origin = server.accounts.origin = f"https://127.0.0.1:{server.server_port}"
        pages = auth_art_pages(ROOT/"guest/unified-auth-ui")
        pages["/auth/firebase/config"] = ("application/json", json.dumps({
            "enabled": True, "expectedOrigin": origin, "googleEnabled": True,
            "signupEnabled": True, "qrEnabled": True}).encode())
        server.oxygen_unified = UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),
            exchange=None, origin=origin, pages=pages, signup_exchange=SimpleNamespace(google_enabled=True,project="synthetic-qa"))
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
                for width, height, theme, unavailable in [(1363,936,"light",False), (390,844,"dark",False),
                                                          (320,568,"light",True)]:
                    release.clear(); requested.clear()
                    ctx = browser.new_context(viewport={"width":width,"height":height}, has_touch=width<500,
                                              is_mobile=width<500, color_scheme=theme, ignore_https_errors=True,
                                              service_workers="block")
                    ctx.add_init_script(f"localStorage.setItem('oxygen-preview-theme','{theme}');")
                    blocked = []
                    def local_only(route):
                        if urlsplit(route.request.url).netloc!=urlsplit(origin).netloc or route.request.method!="GET":
                            blocked.append(route.request.url);return route.abort()
                        return route.continue_()
                    ctx.route("**/*",local_only)
                    page = ctx.new_page()
                    page.set_default_timeout(12000)
                    policy_errors = []
                    page.on("console",lambda m:policy_errors.append(m.text) if "Content Security Policy" in m.text else None)
                    page.goto(origin+"/",wait_until="domcontentloaded")
                    expect(page).to_have_url(origin+"/oxygen-app/")
                    expect(page.locator("html")).to_have_attribute("data-theme",theme)
                    trigger = page.locator("#demo-account-actions a:visible").first
                    trigger.click()
                    dialog = page.locator("#info.guest-auth-chooser")
                    row=dialog.get_by_role("link",name="Continue with Google")
                    expect(row).to_have_attribute("href","/auth/firebase/login")
                    # Request is held on the real handler, not fulfilled by Playwright.
                    expect(row.locator("svg")).to_be_visible()
                    assert requested.wait(4)
                    assert row.locator("img").count()==0
                    if unavailable:
                        original=pages[ART]
                        pages[ART]=("image/png",b"corrupt fixture image")
                    with page.expect_response(lambda r:r.url==origin+ART) as got:
                        release.set()
                    resp=got.value
                    assert resp.status==200 and resp.headers["content-type"]=="image/png"
                    if unavailable:
                        assert resp.body()==b"corrupt fixture image"
                        expect(row.locator("svg")).to_be_visible()
                        expect(row.locator("img")).to_have_count(0)
                        pages[ART]=original
                    else:
                        assert resp.body()==(ROOT/"guest/unified-auth-ui/provider-art/google-g.png").read_bytes()
                        mark=row.locator("img")
                        expect(mark).to_be_visible()
                        assert mark.evaluate("e=>e.complete && e.naturalWidth===200 && e.naturalHeight===204")
                        # Actual painted pixels: not a hidden, transparent or clipped image.
                        bitmap=Image.open(io.BytesIO(mark.screenshot())).convert("RGB")
                        assert sum(n for n, rgb in bitmap.getcolors(1024) if max(rgb)-min(rgb)>45)>=90
                    capture=os.getenv("OXYGEN_COMPACT_AUTH_EVIDENCE")
                    if capture:
                        dialog.screenshot(path=str(Path(capture)/f"chooser-{width}-{theme}.png"))
                    rect=dialog.bounding_box()
                    assert min(444,width-44)<=rect["width"]<=min(444,width-24) and rect["height"]<=height,rect
                    if width>=500 and height>=650:assert rect["height"]<=620,rect
                    expect(dialog.locator(".dialog-close button")).to_be_focused()
                    print(f"MEASURED chooser {width}x{height} {theme}: {rect['width']}x{rect['height']}",flush=True)
                    assert abs(rect["x"]+rect["width"]/2-width/2)<2
                    assert dialog.locator(".dialog-close button").bounding_box()["height"]>=44
                    assert all(x.bounding_box()["height"]>=48 for x in dialog.locator("[data-auth-method]").all())
                    expect(dialog.locator("#dialog-icon img")).to_have_attribute("src","./assets/oxygen-mark.svg")
                    expect(dialog.get_by_role("heading",name="Log in to ChatTPG")).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    expect(dialog).to_contain_text("ChatTPG is independent")
                    expect(dialog.locator("input[type=email]")).to_have_count(1)
                    expect(dialog.locator("input:not([type=email]),textarea")).to_have_count(0)
                    dialog.get_by_role("button",name="Back").click()
                    expect(dialog).to_be_hidden();expect(trigger).to_be_focused()
                    assert not blocked and not policy_errors, (blocked,policy_errors)
                    ctx.close()
                    print(f"PASS HTTPS / → chooser {width}×{height} {theme}, official mark " +
                          ("unavailable fallback" if unavailable else "decoded + painted"),flush=True)
                browser.close()
        finally:
            release.set(); server.shutdown(); server.server_close()


if __name__=="__main__":
    run()
