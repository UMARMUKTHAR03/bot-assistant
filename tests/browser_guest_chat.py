"""Guest Chat lifecycle on built assets, with deterministic synthetic HTTP replies.
Run: OXYGEN_TEST_CHROMIUM=/path/to/chromium python tests/browser_guest_chat.py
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
 if (new URL(url, location).pathname !== '/v1/text') return nativeFetch(url, options);
 const call = {url, body:JSON.parse(options.body), signal:options.signal,
               method:options.method, credentials:options.credentials, redirect:options.redirect};
 calls.push(call);
 return new Promise((resolve,reject) => {
   call.fail = () => reject(new TypeError('sensitive diagnostic'));
   call.answer = (status, json, headers) => resolve(new Response(JSON.stringify(json),{status,headers}));
 });
};
"""


def exercise(page):
    field, stop, retry = (page.locator("#"+name) for name in ("prompt", "stop", "retry-sample"))
    field.click()
    expect(field).to_have_css("outline-style", "none")
    expect(page.locator("#composer")).not_to_have_css("box-shadow", "none")
    field.press("Tab")
    page.keyboard.press("Shift+Tab")
    expect(field).to_be_focused()
    expect(page.locator("#composer")).not_to_have_css("box-shadow", "none")
    limit=page.locator("#guest-prompt-limit")
    field.fill("x"*450);expect(limit).to_have_text("Message length · 450 / 500")
    field.fill("x"*499);field.press("End");field.press("a")
    expect(limit).to_have_text("Message limit reached · 500 / 500")
    field.press("a");assert len(field.input_value())==500
    assert page.evaluate("calls.length")==0
    field.fill("");expect(limit).to_be_hidden()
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
        expect(page.locator("#guest-conversation-title")).to_be_hidden()

    exchanges=(("Hello","How can I help?"),
               ("My favourite colour is blue.","That's a great choice."),
               ("What is my favourite colour?","Blue."),
               ("Next question","Next answer"))
    for i,(question,reply) in enumerate(exchanges):
        if i==1:
            field.fill(question);page.locator("#send").click()
        else:send(question)
        assert count()==i+1
        expect(stop).to_be_visible()
        ctx = page.evaluate("calls.at(-1).body.context")
        assert ctx == [row for q,a in exchanges[max(0,i-2):i] for row in (
            {"role":"user","content":q}, {"role":"assistant","content":a})]
        answer(200, {"reply":reply})
        expect(last).to_have_text(reply)
        title=page.locator("#guest-conversation-title")
        expect(title).to_have_text("Hello")
        assert title.evaluate("e=>e.tagName")== "H1"
        assert title.bounding_box()["width"]<=1
        expect(page.locator(".assistant b.guest-response-label").last).to_have_attribute("aria-level","2")
        expect(page.locator("#landing-disclosure")).to_be_visible()
        expect(page.locator(".legal-links a[data-panel='privacy']")).to_be_visible()
        expect(page.locator(".assistant b.guest-response-label").last).to_have_text("Assistant reply")
        expect(page.locator(".assistant b.guest-response-label img")).to_have_count(0)
        expect(last).to_have_css("box-shadow","none")
        expect(last).not_to_be_focused()
        expect(last).to_have_css("outline-style","none")
        expect(page.locator("#messages")).to_have_attribute("role","log")
        expect(page.locator("#messages")).to_have_attribute("aria-live","polite")
        if page.viewport_size["width"]>1000:
            expect(field).to_be_focused()
            if i==0:
                # Deliberate focus still gets the accessible keyboard ring;
                # only unsolicited movement onto new replies is removed.
                last.focus();expect(last).to_be_focused()
                expect(last).to_have_css("outline-style","solid")
                field.focus()
    send("திரும்ப முயற்சி")
    stop.click()
    assert page.evaluate("calls.at(-1).signal.aborted") and count()==5
    expect(retry).to_be_enabled()
    retry.click()
    assert count()==6
    assert page.evaluate("JSON.stringify(calls[4].body) === JSON.stringify(calls[5].body)")
    answer(200, {"reply":"STALE"}, index=4)
    expect(stop).to_be_visible()
    expect(last).to_contain_text("Waiting")
    answer(503, {"error":"sensitive diagnostic"})
    expect(last).to_contain_text("temporarily unavailable")
    retry.click()
    page.evaluate("calls.at(-1).fail()")
    expect(last).to_contain_text("connection")
    retry.click()
    page.clock.fast_forward(43100)
    expect(last).to_contain_text("timed out")
    assert page.evaluate("calls.at(-1).signal.aborted")
    retry.click()
    answer(429, {"error":"sensitive diagnostic"}, {"Retry-After":"3"})
    expect(retry).to_be_disabled()
    n = count()
    send("keep my draft")
    expect(field).to_have_value("keep my draft")
    assert count()==n
    page.clock.fast_forward(3100)
    expect(retry).to_be_enabled()
    assert count()==n  # No automatic resends on expiry.
    retry.click()
    answer(429, {}, {"Retry-After":"-9000"})
    expect(retry).to_be_disabled()
    new_chat()
    send("first after cooldown")
    expect(field).to_have_value("first after cooldown")
    assert count()==n+1
    page.clock.fast_forward(61000)
    assert count()==n+1
    field.press("Enter")
    expect(stop).to_be_visible()
    assert page.evaluate("calls.at(-1).body.context")==[]
    new_chat()
    answer(200, {"reply":"STALE"})
    expect(page.locator(".assistant")).to_have_count(0)
    send("fresh")
    answer(200, {"reply":"Recovered","truncated":True})
    expect(last).to_have_text("Recovered")
    expect(page.locator(".assistant").last.locator(".guest-reply-limit")).to_have_text("Reply reached the guest response limit. Ask to continue.")
    # Local share/download only: independently branded name and exactly the chosen reply.
    page.locator(".assistant").last.get_by_role("button",name="Share").click()
    expect(page.locator("#reply-share-text")).to_have_value("Recovered")
    with page.expect_download() as result:
        page.locator("#reply-share-download").click()
    assert result.value.suggested_filename=="ChatTPG-reply.txt"
    assert result.value.path().read_bytes()==b"Recovered"
    page.get_by_role("button",name="Close reply text").click()
    send("continue")
    assert page.evaluate("calls.at(-1).body.context.at(-1).content")== "Recovered"
    answer(200, {"reply":"Complete answer","truncated":"true"})
    expect(last).to_have_text("Complete answer")
    expect(page.locator(".assistant").last.locator(".guest-reply-limit")).to_have_count(0)
    assert page.evaluate("calls.every(c=>c.url==='/v1/text' && c.method==='POST' && c.credentials==='omit' && c.redirect==='error')")
    send("Format fixture")
    raw="**Capabilities**\n* Explain **ideas**\n- `code`\n\n3. <img src=x onerror=alert(1)>\n4. <script>alert(1)</script>\n[unsafe](javascript:alert(1))"
    answer(200,{"reply":raw})
    expect(last.locator("ul li")).to_have_count(2)
    expect(last.locator("ol li")).to_have_count(2)
    expect(last.locator("ol")).to_have_attribute("start","3")
    expect(last.locator("strong")).to_have_count(2)
    expect(last.locator("code")).to_have_text("code")
    expect(last.locator("img,script,a")).to_have_count(0)
    expect(last).to_contain_text("<script>alert(1)</script>")
    page.locator(".assistant").last.get_by_role("button",name="Share").click()
    clean="Capabilities\n• Explain ideas\n• code\n\n3. <img src=x onerror=alert(1)>\n4. <script>alert(1)</script>\n[unsafe](javascript:alert(1))"
    expect(page.locator("#reply-share-text")).to_have_value(clean)
    page.get_by_role("button",name="Close reply text").click()
    send("next fixture")
    assert page.evaluate("calls.at(-1).body.context.at(-1).content")==raw
    assert "sensitive diagnostic" not in page.locator("body").inner_text()


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        work=Path(tmp)
        for folder in ("guest/public-preview","guest/before-login","guest/oxygen-private-preview/ui","scripts"):
            shutil.copytree(ROOT/folder,work/folder)
        subprocess.run(["node",str(work/"scripts/build_unified_guest.mjs"),str(work)],check=True,
                       env={**os.environ,"OXYGEN_PUBLIC_GUEST_FILES":"bounded"})
        dist=work/"public-preview-dist/oxygen-app"
        markup=(dist/"index.html").read_text()
        assert '<span id="conversation-disclosure" data-oxygen-text="ChatTPG can make mistakes. Verify important replies.">ChatTPG can make mistakes. Verify important replies.</span>' in markup
        assert "These replies are simulated." not in markup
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
            print(f"PASS {width}x{height}: context, stop/retry/stale, failures, cooldown, new chat")
        browser.close()


if __name__=="__main__":
    run()
