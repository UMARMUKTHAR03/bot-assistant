"""Real guest TXT and PDF parsing on loopback, plus canceled-response guards.
OXYGEN_TEST_CHROMIUM=/path/to/chromium python tests/browser_guest_files.py
"""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from test_guest_files import GuestAPI, MINIMAL_PDF

ROOT = Path(__file__).resolve().parents[1]

# Pause just after decoding the real HTTP reply. This deterministically exercises the
# window in which a cancel, replacement, or removal can make its result stale.
DELAY_JSON = """
const originalJson = Response.prototype.json;
Response.prototype.json = async function(...args) {
  const data = await originalJson.apply(this, args);
  if (this.url.endsWith('/v1/files') && window.delayFileResult) {
    await new Promise(resolve => { window.releaseFileResult = resolve; document.body.dataset.fileResultPaused = 'yes'; });
  }
  return data;
};
"""


def exercise(page, posts, origin):
    file = page.locator("#guest-file-input")
    status, submit, remove = [page.locator("#guest-file-" + v) for v in ("status", "submit", "remove")]
    output = page.locator("#guest-file-extracted pre")
    draft = page.locator("#prompt")
    page.locator("#more").click()
    expect(page.locator("#guest-file-pick")).to_contain_text("Add files")
    expect(page.locator('#tools-menu button[data-dialog="files"]')).to_be_hidden()
    expect(page.locator("#tools-menu")).not_to_contain_text("2 MB max")
    page.keyboard.press("Escape")
    draft.fill("Keep this draft")
    page.context.add_cookies([{"name": "fixture", "value": "omit", "url": origin}])

    def pick(name, mime, raw):
        count = len(posts)
        file.set_input_files({"name": name, "mimeType": mime, "buffer": raw})
        expect(status).to_contain_text("Ready to upload")
        expect(submit).to_be_visible()
        assert len(posts) == count, "Choosing a file must not submit it"

    # The server's 12,000-character limit counts Unicode code points, not JS UTF-16 units.
    mixed = ("🟢" + "a" * 11999)
    pick("sample.txt", "text/plain", mixed.encode())
    submit.click()
    expect(status).to_have_text("Parsed 12000 chars")
    assert output.text_content() == mixed
    remove.click()
    expect(output).to_have_text("")
    expect(draft).to_have_value("Keep this draft")

    pick("sample.pdf", "application/pdf", MINIMAL_PDF)
    submit.click()
    expect(status).to_contain_text("1/1 pages")
    expect(output).to_contain_text("Hello Oxygen PDF")
    remove.click()

    for action in ("cancel", "remove"):
        pick("delayed.txt", "text/plain", b"Temporary sample")
        page.evaluate("window.delayFileResult=true; delete document.body.dataset.fileResultPaused")
        submit.click()
        expect(page.locator("body")).to_have_attribute("data-file-result-paused", "yes")
        page.locator("#guest-file-" + action).click()
        page.evaluate("window.releaseFileResult(); window.delayFileResult=false")
        # Run a new frame to let pending promise callbacks run before inspecting.
        page.evaluate("new Promise(requestAnimationFrame)")
        assert output.text_content() == ""
        if action == "cancel":
            expect(status).to_contain_text("Stopped waiting")
            remove.click()
        else:
            expect(status).to_have_text("")
    assert len(posts) == 4
    assert all(v == (origin, origin + "/", None) for v in posts), "Exact origin, root referrer and no cookies"
    expect(draft).to_have_value("Keep this draft")


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        work = Path(tmp)
        for folder in ("guest/public-preview", "guest/before-login", "guest/oxygen-private-preview/ui", "scripts"):
            shutil.copytree(ROOT / folder, work / folder)
        subprocess.run(["node", str(work/"scripts/build_unified_guest.mjs"), str(work)], check=True,
                       env={**os.environ, "OXYGEN_PUBLIC_GUEST_FILES": "bounded"})
        dist = work/"public-preview-dist/oxygen-app"
        browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),
                                     args=["--disable-dev-shm-usage"])
        try:
            for width, height, touch in ((1366, 850, False), (390, 844, True)):
                posts = []
                class Handler(SimpleHTTPRequestHandler):
                    def do_POST(self):
                        posts.append(tuple(self.headers.get(k) for k in ("Origin", "Referer", "Cookie")))
                        if not api.handle(self):
                            self.send_error(404)

                    def log_message(self, *_):
                        pass

                    def end_headers(self):
                        self.send_header("Referrer-Policy", "no-referrer")
                        return super().end_headers()

                with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(dist))) as srv:
                    origin = f"http://127.0.0.1:{srv.server_port}"
                    api = GuestAPI(origin, local_test=True, files_enabled=True)
                    Thread(target=srv.serve_forever, daemon=True).start()
                    ctx = browser.new_context(viewport={"width": width, "height": height},
                                              is_mobile=touch, has_touch=touch, service_workers="block")
                    try:
                        ctx.route("**/*", lambda r: r.continue_() if urlsplit(r.request.url).netloc ==
                                  urlsplit(origin).netloc else r.abort())
                        ctx.add_init_script(DELAY_JSON)
                        page = ctx.new_page()
                        page.goto(origin + "/index.html?test=consent")
                        exercise(page, posts, origin)
                        print(f"PASS {width}x{height}: explicit consent, exact origin, real Unicode TXT/PDF, cancel/remove")
                    finally:
                        ctx.close()
                        srv.shutdown()
        finally:
            browser.close()


if __name__ == "__main__":
    run()
