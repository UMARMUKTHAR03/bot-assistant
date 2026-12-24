"""DOD call navigation, privacy and brand regression against a real local server.
Uses disposable accounts and injected microphone; never uses physical media or an external provider.
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright

from tests.browser_assistant_controls import Quiet, MEDIA, ready
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs


def run():
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(temp), lambda path: Chat(path, MockAdapter()))
        server.local_personal_keys = False
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}"
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"), args=["--disable-background-networking"])
            for width, height in ((1363, 936), (390, 844)):
                mobile = width <= 672
                ctx = browser.new_context(viewport=dict(width=width,height=height), is_mobile=mobile, has_touch=mobile, service_workers="block")
                errors, blocked, payloads = [], [], []
                def route(req):
                    if req.request.url.startswith(origin+"/"):
                        if req.request.url == origin+"/api/chat" and req.request.method == "POST":
                            payloads.append(req.request.post_data_json)
                        return req.continue_()
                    blocked.append(req.request.url)
                    return req.abort()
                ctx.route("**/*", route)
                ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register", headers={"Origin": origin}, data={
                    "name": "DOD fixture", "email": secrets.token_hex(8)+"@example.test", "password": secrets.token_urlsafe(17)}).ok
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(origin, wait_until="domcontentloaded")
                ready(page, "window.account && !input.disabled && micConfig?.ready && profile?.name")
                page.evaluate("""() => {openMicrophone=async (session,valid,onSamples)=>{
                    if (!valid()) return;
                    if (fx.rejectCall) {fx.rejectCall=false;throw new DOMException("Fixture denied","NotAllowedError");}
                    fx.micStarts++;
                    fx.samples=onSamples;
                    session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
                };}""")
                loc=page.locator
                act=(lambda el:el.tap()) if mobile else (lambda el:el.click())
                # Brand remains transparent and independent; profile artwork is separate.
                expect(loc(".sidebar-brand")).to_have_text("Chat TPG")
                expect(loc(".sidebar-brand-independence")).to_have_text("Independent AI workspace")
                expect(loc("#dot-mode-btn .sidebar-dot-icon use")).to_have_attribute("href", "#icon-dod-launcher")
                expect(loc("#profile-identity [data-assistant-avatar]")).to_have_attribute("href", "#icon-cloud")
                if mobile: act(loc("#sidebar-toggle"))
                act(loc("#dot-mode-btn"))
                ready(page, "activeThreadId==='dot' && !input.disabled")
                expect(loc("#profile-identity [data-assistant-name]")).to_have_text("DOD")
                expect(loc("#sidebar-call-dot")).to_have_attribute("hidden","")
                page.evaluate("fx.rejectCall=true")
                act(loc("#call-open"))
                ready(page, "activeCall?.phase==='Microphone unavailable'")
                expect(loc("#sidebar-call-dot")).to_have_attribute("hidden","")
                expect(loc("#call-detail")).to_contain_text("Allow microphone access")
                act(loc("#call-end"))
                ready(page,"activeCall===null")
                assert page.evaluate("fx.micStarts===0")
                act(loc("#call-open"))
                ready(page, "activeCall?.phase==='Listening' && activeCall.connected")
                session = page.evaluate("activeCall.id")
                expect(loc("#sidebar-call-dot")).not_to_have_attribute("hidden","")
                if not mobile:
                    act(loc("#sidebar-close-btn"))
                    expect(loc("#sidebar-call-dot")).to_be_visible()
                    expect(loc("#sidebar-call-dot .sidebar-call-label")).not_to_be_visible()
                    act(loc("#sidebar-close-btn"))
                # Navigation must preserve microphone session and the DOD call ID.
                if mobile: act(loc("#sidebar-toggle"))
                act(loc("#new-chat-btn"))
                ready(page, "activeThreadId==='__draft__' && !input.disabled && !handleCallText")
                assert page.evaluate("activeCall.id") == session
                assert page.evaluate("activeCall.minimized && activeCall.threadId==='dot' && fx.micStarts===1 && fx.micStops===0")
                expect(loc("#call-bar")).to_be_visible()
                expect(loc("#sidebar-call-dot")).not_to_have_attribute("hidden","")
                loc("#message").fill("This belongs only to the new chat")
                act(loc("#send"))
                ready(page, "visibleMessages.some(m=>m.content==='Mock reply: This belongs only to the new chat')")
                assert payloads and payloads[-1]["threadId"] == "__draft__" and "voice" not in payloads[-1], payloads
                assert page.evaluate("activeCall.id") == session and page.evaluate("activeCall.lines.length") == 0
                if mobile: act(loc("#sidebar-toggle"))
                act(loc("#dot-mode-btn"))
                ready(page, "activeThreadId==='dot' && !!handleCallText")
                assert page.evaluate("activeCall.id") == session
                assert not page.evaluate("visibleMessages.some(m=>m.content==='This belongs only to the new chat')")
                expect(loc("#sidebar-call-dot")).not_to_have_attribute("hidden","")
                act(loc("#bar-end"))
                ready(page, "activeCall===null && fx.micStops===1")
                expect(loc("#sidebar-call-dot")).to_have_attribute("hidden","")
                assert not blocked and not errors,(blocked, errors)
                print(f"PASS {width}x{height}: independent branding, DOD call across chats, independent chat routing, return and real end", flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    run()
