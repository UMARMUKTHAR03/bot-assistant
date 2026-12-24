"""Guest image generation lifecycle on built assets, with deterministic synthetic HTTP replies.
Run: OXYGEN_TEST_CHROMIUM=/path/to/chromium python tests/browser_guest_images.py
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
 if (new URL(url, location).pathname !== '/v1/images') return nativeFetch(url, options);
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
    count = lambda:page.evaluate("calls.length")
    def answer(code, data, index=-1, extra=None):
        page.evaluate("([i,s,d,h]) => calls.at(i).answer(s,d,h)",
                      [index,code,data,{"Content-Type":"application/json",**(extra or {})}])
    preview=page.locator("#guest-image-preview")
    status=page.locator("#guest-image-status")
    stop=page.locator("#guest-image-stop")
    retry=page.locator("#guest-image-retry")
    field=page.locator("#image-description")
    generate=page.get_by_role("button",name="Generate image",exact=True)
    expect(page.locator("#image-help")).to_contain_text("Cloudflare")
    expect(page.locator("#image-aspect-ratio")).to_be_disabled()
    field.fill("Test flower")
    assert count()==0
    generate.click()
    # Avoid accumulating paid work on duplicate Submit; local fixture ignores abort.
    generate.click()
    assert count()==1
    assert page.evaluate("calls[0].body")=={"prompt":"Test flower","aspectRatio":"auto"}
    assert page.evaluate("calls.every(c=>c.url==='/v1/images' && c.method==='POST' && c.credentials==='omit' && c.redirect==='error' && c.policy==='same-origin' && c.referrer==='/' && c.mode==='same-origin')")
    stop.click()
    assert page.evaluate("calls[0].signal.aborted")
    retry.click()
    png="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    result={"mimeType":"image/png","dataBase64":png,"isFixture":True}
    answer(200,result,0)
    expect(preview).to_be_hidden()
    answer(200,result)
    expect(preview).to_be_visible()
    expect(status).to_contain_text("fixture")
    expect(page.locator("#guest-image-download")).to_have_attribute("download","oxygen-guest-image.png")
    generate.click(); answer(503,{"error":"private diagnostic"})
    expect(status).to_contain_text("unavailable")
    retry.click(); answer(200,{"mimeType":"text/plain","dataBase64":png})
    expect(status).to_contain_text("unavailable")
    retry.click(); answer(429,{},extra={"X-Oxygen-Reason":"provider_limited"})
    expect(status).to_contain_text("provider is limiting requests")
    assert "seconds" not in status.inner_text()  # Reset unknown; do not invent one.
    retry.click(); answer(504,{},extra={"X-Oxygen-Reason":"provider_timeout"})
    expect(status).to_contain_text("timed out")
    retry.click(); answer(429,{},extra={"Retry-After":"2","X-Oxygen-Reason":"local_quota"})
    expect(status).to_contain_text("ChatTPG guest quota")
    expect(status).to_contain_text("2 seconds")
    n=count(); retry.click(); assert count()==n
    page.clock.fast_forward(2200); assert count()==n
    retry.click(); expect(stop).to_be_visible()
    page.locator("#panel .back-link").click()
    assert page.evaluate("calls.at(-1).signal.aborted")
    answer(429,{},extra={"Retry-After":"80"})  # Stale response cannot throttle the next view.
    expect(preview).to_have_count(0)
    assert "private diagnostic" not in page.locator("body").inner_text()
    assert count()==n+1
    page.locator("#more").click()
    page.locator('#tools-menu [data-dialog="create"]').click()
    expect(field).to_be_visible()
    for _ in range(2):
        page.evaluate("document.getElementById('panel').hidden = true")
        expect(preview).to_have_count(0)
        page.evaluate("document.getElementById('panel').hidden = false")
        expect(preview).to_have_count(1)
    field.fill("Second description")
    generate.click(); assert count()==n+2
    answer(200,result)
    expect(preview).to_be_visible()
    generate.click()
    if not page.locator("#new-chat").is_visible() or page.locator("#sidebar").evaluate("e=>e.inert"):
        for id_ in ("#rail-open","#open-sidebar"):
            if page.locator(id_).is_visible():
                page.locator(id_).click();break
    page.locator("#new-chat").click()
    assert page.evaluate("calls.at(-1).signal.aborted")
    answer(200,result);expect(preview).to_have_count(0)


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        work=Path(tmp)
        for folder in ("guest/public-preview","guest/before-login","guest/oxygen-private-preview/ui","scripts"):
            shutil.copytree(ROOT/folder,work/folder)
        subprocess.run(["node",str(work/"scripts/build_unified_guest.mjs"),str(work)],check=True,
                       env={**os.environ,"OXYGEN_PUBLIC_GUEST_FILES":"bounded", "OXYGEN_GUEST_IMAGES":"cloudflare-free"})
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
            page.goto("https://oxygen.test/index.html#?panel=images")
            exercise(page)
            assert not errors,errors
            assert not denied,denied
            ctx.close()
            print(f"PASS {width}x{height}: explicit image generation, download, Stop, retries, quota, navigation")
        browser.close()


if __name__=="__main__":
    run()
