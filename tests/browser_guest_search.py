"""Guest Web Search lifecycle on built assets, with deterministic synthetic HTTP replies.
Run: OXYGEN_TEST_CHROMIUM=/path/to/chromium python tests/browser_guest_search.py
"""
import mimetypes
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
# Intentionally ignore abort, including when fetching the response body would be late.
# This tests whether *application* state, not only the network layer, gates stale writes.
STUB = """
const nativeFetch = window.fetch.bind(window);
window.calls = [];
window.fetch = (url, options) => {
 if (new URL(url, location).pathname !== '/v1/search') return nativeFetch(url, options);
 const call = {url, body:JSON.parse(options.body), signal:options.signal,
               method:options.method, credentials:options.credentials, redirect:options.redirect, mode:options.mode, referrer:options.referrer, policy:options.referrerPolicy};
 calls.push(call);
 return new Promise((resolve,reject) => {
   call.fail = () => reject(new TypeError('sensitive diagnostic'));
   call.answer = (status, json, headers) => resolve(new Response(JSON.stringify(json),{status,headers}));
 });
};
"""


def exercise(page):
    field, stop, retry = (page.locator("#"+name) for name in ("prompt", "stop", "retry-sample"))
    last = page.locator(".assistant .message-text").last
    def send(text):
        field.fill(text)
        field.press("Enter")
    def count():
        return page.evaluate("calls.length")
    def answer(status, data, headers=None, index=-1):
        page.evaluate("([i,s,d,h]) => calls.at(i).answer(s,d,h)", [index, status, data, headers or {}])
    def new_chat():
        # Use the visible button, including opening the compact rail or touch drawer.
        if not page.locator("#new-chat").is_visible() or page.locator("#sidebar").evaluate("s=>s.inert"):
            for btn in ("#open-sidebar", "#rail-open"):
                if page.locator(btn).is_visible():
                    page.locator(btn).click()
                    break
        page.locator("#new-chat").click()

    def mode():
        page.locator("#more").click()
        page.locator("#search-mode").click()
        expect(field).to_have_attribute("placeholder","Search the web")
    mode()
    notice=page.locator("#guest-search-consent")
    expect(notice).to_be_visible();expect(notice).to_contain_text("Send shares only this query with Tavily")
    expect(page.locator("#composer")).to_have_css("border-radius","26px")
    status=page.locator("#status")
    expect(status).to_have_text("Web search")
    expect(status).to_have_attribute("role","status")
    expect(status).to_have_class("status sr-only")
    assert status.bounding_box()["height"]<=1
    expect(page.locator("#search-chip")).to_have_accessible_name("Turn off web search")
    page.locator("#search-chip").click();expect(notice).to_be_hidden();expect(field).to_be_focused();expect(status).not_to_have_class("status sr-only")
    mode();expect(notice).to_be_visible()
    page.evaluate("oxygenPreference='ta';applyOxygenLocale()")
    expect(field).to_have_attribute("placeholder","இணையத்தில் தேடவும்")
    page.evaluate("oxygenPreference='en';applyOxygenLocale()")
    field.fill("SpaceX latest news")
    assert count()==0
    page.evaluate("historyTurns=[{role:'user',content:'PRIVATE context'}]")
    field.press("Enter")
    assert page.evaluate("calls[0].body")=={"query":"SpaceX latest news"}
    headers={"Content-Type":"application/json"}
    row={"title":"<b>Guide</b>","url":"https://example.org/guide","snippet":"a short excerpt"}
    row["sourceDate"]="2026-12-22"
    answer(200,{"newsWindow":"week","sources":[row,dict(row,url="http://unsafe.test")]},headers)
    expect(last).to_contain_text("not independently verified")
    expect(last).to_contain_text("past 7 days")
    expect(last).to_contain_text("Tavily estimate")
    expect(last.locator("time")).to_have_attribute("datetime","2026-12-22")
    link=last.locator("a")
    expect(link).to_have_count(1)
    expect(link).to_have_text("<b>Guide</b>")
    expect(link).to_have_attribute("rel","noopener noreferrer")
    expect(link).to_have_attribute("href",row["url"])
    assert not last.locator("b").count()
    send("second");stop.click(); expect(last).to_contain_text("Stopped waiting")
    retry.click()
    assert count()==3 and page.evaluate("calls[1].signal.aborted")
    answer(200,{"sources":[]},headers,index=1);expect(last).to_contain_text("Searching")
    answer(429,{},{"Retry-After":"2"});expect(retry).to_be_disabled()
    send("not yet");expect(field).to_have_value("not yet");assert count()==3
    page.clock.fast_forward(2100);expect(retry).to_be_enabled();assert count()==3
    retry.click();answer(503,{"error":"sensitive diagnostic"});expect(last).to_contain_text("unavailable")
    retry.click();answer(200,{"newsWindow":"day","sources":[]},headers);expect(last).to_contain_text("No broader search")
    send("unfinished");new_chat()
    assert page.evaluate("calls.at(-1).signal.aborted")
    answer(200,{"sources":[row]},headers)
    expect(page.locator(".assistant")).to_have_count(0)
    mode();send("slow");page.clock.fast_forward(25100);expect(last).to_contain_text("timed out")
    assert page.evaluate("calls.at(-1).signal.aborted")
    assert page.evaluate("calls.every(c=>c.url==='/v1/search'&&c.method==='POST'&&c.credentials==='omit'&&c.redirect==='error' && c.policy==='same-origin' && c.referrer==='/' && c.mode==='same-origin')")
    assert "sensitive diagnostic" not in page.locator("body").inner_text()


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        work=Path(tmp)
        for folder in ("guest/public-preview","guest/before-login","guest/oxygen-private-preview/ui","scripts"):
            shutil.copytree(ROOT/folder,work/folder)
        subprocess.run(["node",str(work/"scripts/build_unified_guest.mjs"),str(work)],check=True,
                       env={**os.environ,"OXYGEN_PUBLIC_GUEST_FILES":"bounded","OXYGEN_GUEST_SEARCH":"tavily-basic"})
        dist=work/"public-preview-dist/oxygen-app"
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),
                                   args=["--disable-dev-shm-usage"])
        for width,height,touch in ((1366,850,False),(390,844,True)):
            ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,
                                    is_mobile=touch,reduced_motion="reduce",service_workers="block")
            denied=[]
            def route(r):
                u=urlsplit(r.request.url)
                f=(dist/u.path.lstrip("/")).resolve()
                if u.netloc=="oxygen.test" and f.is_relative_to(dist) and f.is_file():
                    r.fulfill(path=str(f),content_type=mimetypes.guess_type(f)[0] or "application/octet-stream")
                else:
                    denied.append(r.request.url)
                    r.abort()
            ctx.route("**/*",route)
            ctx.add_init_script(STUB)
            page=ctx.new_page()
            errors=[]
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.clock.install()
            page.goto("https://oxygen.test/index.html")
            exercise(page)
            assert not errors,errors
            assert not denied,denied
            ctx.close()
            print(f"PASS {width}x{height}: opt-in, query isolation, source links, Stop/Retry, limits, stale results, New Chat")
        browser.close()


if __name__=="__main__":
    run()
