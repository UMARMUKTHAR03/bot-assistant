"""Real local Playwright Chromium browser session for 'Your dot's browser' + Take over."""

import queue
from concurrent.futures import Future
from threading import Thread
from urllib.parse import urlsplit


ALLOWED_SCHEMES = {"http", "https"}
VIEWPORT = {"width": 1024, "height": 640}


def validate_http_url(raw):
    text = (raw or "").strip()
    if not text:
        raise ValueError("Enter a URL or search query.")
    if "://" not in text:
        if "." in text and " " not in text:
            text = "https://" + text
        else:
            from urllib.parse import quote
            return f"https://en.wikipedia.org/wiki/Special:Search?search={quote(text)}"
    parsed = urlsplit(text)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES or not parsed.hostname:
        raise ValueError("Only http:// and https:// URLs are allowed.")
    return text


class DotBrowserManager:
    """Thread-safe controller owning a dedicated Playwright Chromium worker thread."""

    def __init__(self):
        self._tasks = queue.Queue()
        self._thread = None
        self._control = "dot"
        self._active = False
        self._last_url = "about:blank"
        self._last_title = "New Tab"
        self._last_jpeg = b""

    def status(self):
        return {
            "active": self._active,
            "control": self._control,
            "url": self._last_url,
            "title": self._last_title,
            "width": VIEWPORT["width"],
            "height": VIEWPORT["height"],
        }

    def _ensure_worker(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = Thread(target=self._worker_loop, daemon=True, name="dot-browser")
        self._thread.start()

    def _submit(self, fn, timeout=25):
        self._ensure_worker()
        fut = Future()
        self._tasks.put((fn, fut))
        return fut.result(timeout=timeout)

    def _worker_loop(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport=VIEWPORT)
            page = context.new_page()
            self._active = True
            try:
                while True:
                    item = self._tasks.get()
                    if item is None:
                        break
                    fn, fut = item
                    try:
                        fut.set_result(fn(page))
                    except Exception as exc:
                        if not fut.done():
                            fut.set_exception(exc)
            finally:
                self._active = False
                context.close()
                browser.close()

    def _refresh_meta(self, page):
        self._last_url = page.url or "about:blank"
        try:
            self._last_title = page.title() or self._last_url
        except Exception:
            self._last_title = self._last_url
        self._last_jpeg = page.screenshot(type="jpeg", quality=72)

    def navigate(self, url_or_query):
        target = validate_http_url(url_or_query)

        def _go(page):
            page.goto(target, wait_until="domcontentloaded", timeout=20_000)
            try:
                page.wait_for_load_state("networkidle", timeout=2_500)
            except Exception:
                pass
            self._refresh_meta(page)
            return self.status()

        return self._submit(_go, timeout=28)

    def screenshot(self):
        if not self._active:
            return None

        def _snap(page):
            self._refresh_meta(page)
            return self._last_jpeg

        return self._submit(_snap, timeout=10)

    def cached_screenshot(self):
        return self._last_jpeg

    def set_control(self, control):
        if control not in ("dot", "user"):
            raise ValueError("Control must be 'dot' or 'user'.")
        self._control = control
        return self.status()

    def interact(self, action, payload):
        def _act(page):
            if action == "click":
                x = max(0, min(VIEWPORT["width"], float(payload.get("x", 0))))
                y = max(0, min(VIEWPORT["height"], float(payload.get("y", 0))))
                page.mouse.click(x, y)
            elif action == "type":
                page.keyboard.type(str(payload.get("text", "")), delay=15)
            elif action == "key":
                page.keyboard.press(str(payload.get("key", "Enter")))
            elif action == "scroll":
                dx = float(payload.get("dx", 0))
                dy = float(payload.get("dy", 240))
                page.mouse.wheel(dx, dy)
            elif action == "back":
                page.go_back(wait_until="domcontentloaded", timeout=10_000)
            elif action == "reload":
                page.reload(wait_until="domcontentloaded", timeout=15_000)
            else:
                raise ValueError("Unsupported browser action.")
            try:
                page.wait_for_timeout(350)
            except Exception:
                pass
            self._refresh_meta(page)
            return self.status()

        return self._submit(_act, timeout=20)

    def read_text(self, limit=3000):
        if not self._active:
            return ""

        def _read(page):
            self._refresh_meta(page)
            text = page.evaluate("() => document.body ? document.body.innerText : ''")
            return " ".join((text or "").split())[:limit]

        return self._submit(_read, timeout=10)

    def close(self):
        if self._thread is not None and self._thread.is_alive():
            self._tasks.put(None)
            self._thread.join(timeout=5)
        self._active = False
