"""Research evidence brief lifecycle on built assets, with deterministic synthetic HTTP replies.
Run: OXYGEN_TEST_CHROMIUM=/path/to/chromium python tests/browser_guest_research.py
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
 if (new URL(url, location).pathname !== '/v1/research') return nativeFetch(url, options);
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
    def open_brief():
        for selector in ("#rail-open","#open-sidebar"):
            btn=page.locator(selector)
            if page.locator("#sidebar").evaluate("s=>s.inert") and btn.is_visible():
                btn.click()
        page.locator("#sidebar button[data-sidebar-research]").first.click()
        pop=page.locator("#sidebar-research-popover")
        expect(pop.locator(".research-popover-actions .primary")).to_have_count(1)
        expect(pop.locator(".research-popover-actions .primary")).to_have_text("Start research")
        page.locator("#guest-brief-open").click()
    q=page.locator("#guest-brief-query");consent=page.locator("#guest-brief-opt-in")
    run=page.locator("#guest-research-run");status=page.locator("#guest-research-status")
    out=page.locator("#guest-research-results");stop=page.locator("#guest-research-cancel")
    count=lambda:page.evaluate("calls.length")
    def answer(data,code=200,index=-1,headers=None):
        page.evaluate("([i,s,d,h])=>calls.at(i).answer(s,d,h)",[index,code,data,headers or {"Content-Type":"application/json"}])
    # The composer menu offers the same actual signed-out briefing surface.
    page.evaluate("document.documentElement.dataset.theme='dark'")
    page.locator("#more").click()
    row=page.locator('#tools-menu [data-dialog="research"]')
    assert row.evaluate("e=>Boolean(e.compareDocumentPosition(document.querySelector('.guest-tools-label')) & Node.DOCUMENT_POSITION_FOLLOWING)")
    row.click();expect(q).to_be_focused();assert count()==0;expect(consent).not_to_be_checked()
    assert run.evaluate("e=>getComputedStyle(e).backgroundColor") != page.locator("#guest-brief-close").evaluate("e=>getComputedStyle(e).backgroundColor")
    page.locator("#guest-brief-close").click()
    open_brief()
    page.evaluate("historyTurns=[{role:'user',content:'PRIVATE chat'}]")
    q.fill("An evidence question");assert count()==0
    expect(consent).not_to_be_checked();run.click()
    assert page.evaluate("calls[0].body")=={"query":"An evidence question","synthesize":False}
    row={"title":"<b>Reference</b>","url":"https://example.org/source","id":1,"snippet":"A short source excerpt."}
    brief={"sources":[row],"partial":"quota","interpretation":"unverified","findings":[
        {"id":1,"quote":"short source","interpretation":"Restricted to this evidence."}],"passes":1}
    # Python bounds by Unicode code points, not UTF-16 units. This valid result
    # used to be discarded as "Research unavailable" even with HTTP 200.
    row["snippet"] += "🔥" + "x" * (499 - len(row["snippet"]))
    assert len(row["snippet"]) == 500
    answer(brief)
    expect(status).to_contain_text("Partial brief");expect(out.locator("a")).to_have_text(row["title"])
    expect(out.locator("a")).to_have_attribute("rel","noopener noreferrer")
    assert "interpretations" not in out.inner_text(); assert not out.locator("b").count()
    consent.check();run.click(); assert page.evaluate("calls[1].body.synthesize")
    expect(consent).not_to_be_checked()
    answer(brief);expect(out).to_contain_text("Unverified model interpretations")
    expect(out).to_contain_text("[1] Restricted to this evidence.")
    run.click(); assert not page.evaluate("calls[2].body.synthesize")
    stop.click();expect(status).to_contain_text("Stopped waiting")
    run.click();answer(brief,index=2);expect(status).to_contain_text("Collecting")
    answer({},429,headers={"Retry-After":"2","X-Oxygen-Reason":"local_quota"});expect(status).to_contain_text("ChatTPG guest quota")
    run.click();assert count()==4
    page.clock.fast_forward(2100);assert count()==4
    consent.check();run.click()
    answer(dict(brief,findings=[{"id":2,"quote":"fake","interpretation":"Wrong finding"}]))
    expect(status).to_contain_text("No validated interpretation");assert "Wrong finding" not in out.inner_text()
    run.click();page.locator("#guest-brief-close").click();assert page.evaluate("calls.at(-1).signal.aborted")
    open_brief();answer(brief);expect(q).to_have_value("");assert not out.inner_text()
    q.fill("slow question");run.click();page.clock.fast_forward(85100);expect(status).to_contain_text("timed out")
    assert page.evaluate("calls.at(-1).signal.aborted");assert count()==7
    assert page.evaluate("calls.every(c=>c.method==='POST'&&c.credentials==='omit'&&c.redirect==='error'&&c.policy==='same-origin'&&c.referrer==='/'&&c.mode==='same-origin')")


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        work=Path(tmp)
        for folder in ("guest/public-preview","guest/before-login","guest/oxygen-private-preview/ui","scripts"):
            shutil.copytree(ROOT/folder,work/folder)
        subprocess.run(["node",str(work/"scripts/build_unified_guest.mjs"),str(work)],check=True,
                       env={**os.environ,"OXYGEN_PUBLIC_GUEST_FILES":"bounded","OXYGEN_GUEST_SEARCH":"tavily-basic","OXYGEN_GUEST_RESEARCH":"brief","OXYGEN_GUEST_RESEARCH_SYNTHESIS":"groq-snippets"})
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
            print(f"PASS {width}x{height}: research consent per run, numbered evidence, partial results, quoted interpretations, cancel/retry and stale results")
        browser.close()


if __name__=="__main__":
    run()
