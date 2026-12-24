"""Observable desktop recording geometry; local UI/disposable accounts only.
Synthetic media and touch viewports do not establish physical-device behavior.
"""
from functools import partial
import os,re,secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import MEDIA,Quiet,ready,call_options
from tests.browser_tod_background_call import CAPTURE

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,theme in [(1918,896,"dark"),(1363,936,"light"),(390,844,"dark"),(320,568,"light")]:
                mobile=w<=672
                ctx=b.new_context(viewport={"width":w,"height":h},is_mobile=mobile,has_touch=mobile,service_workers="block",reduced_motion="reduce")
                errors,blocked=[],[]
                def route(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    blocked.append(r.request.url);return r.abort()
                ctx.route("**/*",route);ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"TOD fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)}).ok
                p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
                p.on("dialog",lambda d:d.accept() if d.message.startswith("Keep this TOD call") else d.dismiss())
                p.goto(origin,wait_until="domcontentloaded")
                ready(p,"window.account && !input.disabled && micConfig?.ready && profile?.name")
                p.evaluate(CAPTURE);p.evaluate("theme=>applyTheme(theme)",theme)
                l=p.locator
                act=(lambda element:element.tap()) if mobile else (lambda element:element.click())
                proof=os.getenv("TOD_REFERENCE_PROOF")
                def screenshot(label):
                    if proof:
                        directory=Path(proof);directory.mkdir(parents=True,exist_ok=True)
                        p.screenshot(path=str(directory/f"{w}-{theme}-{label}.png"),animations="disabled")
                def boxes_close(a,b):
                    assert abs(a["x"]-b["x"])<1 and abs(a["y"]-b["y"])<1,(a,b)
                def inside(node):
                    r=node.bounding_box()
                    assert r and r["x"]>=-.5 and r["y"]>=-.5 and r["x"]+r["width"]<=w+.5 and r["y"]+r["height"]<=h+.5,r
                    return r
                if mobile:act(l("#sidebar-toggle"))
                act(l("#dot-mode-btn"));ready(p,"activeThreadId==='dot' && !input.disabled")
                header=l(".header-actions")
                more=l("#assistant-menu");summary=l("#profile-open")
                assert header.locator(":scope > :visible").count()==3
                expect(l("#sidebar-call-dot")).to_have_attribute("hidden","")
                # The initial inactive summary rail can remain open as a call starts.
                if not mobile:
                    act(summary);expect(summary).to_have_attribute("aria-expanded","true")
                    expect(l("#profile-identity")).to_be_hidden()
                act(l("#call-open"));ready(p,"activeCall?.connected && activeCall.background")
                expect(l("#call-open")).to_have_attribute("aria-pressed","true")
                expect(l("#call-open")).to_have_attribute("aria-label","Active call")
                expect(l("#dot-mode-btn")).to_have_attribute("aria-label","TOD, call in progress")
                expect(l("#sidebar-call-dot")).not_to_have_attribute("hidden","")
                expect(l(".phone-tod-tab")).to_have_attribute("aria-label","TOD, call in progress")
                expect(l(".phone-tod-call")).not_to_have_attribute("hidden","")
                assert header.locator(":scope > :visible").count()==3
                expect(l("#assistant-menu #call-options-toggle")).to_be_hidden()
                assert l("#sidebar-call-dot").locator(".sidebar-call-label").evaluate("(el)=>el.getBoundingClientRect().width<=1 && el.getBoundingClientRect().height<=1")
                green=l("#sidebar-call-dot use").evaluate("(el)=>getComputedStyle(el.closest('svg')).color")
                colors=list(map(int,re.findall(r"\d+",green)))
                assert len(colors)>=3 and colors[1]>colors[0]*1.3 and colors[1]>colors[2],green
                card=l("#call-panel");r=inside(card)
                if w==1918:
                    assert 335<=r["width"]<=345 and 119<=r["height"]<=139,r
                assert card.locator(".call-controls button:visible").count()==2
                for button,name in [(l("#call-mute"),"Mute"),(l("#call-end"),"End call")]:
                    expect(button).to_have_attribute("aria-label",name)
                    button_box=inside(button);assert button_box["height"]>=44 and button_box["width"]>=44,button_box
                    assert button.locator(".call-control-icon").is_visible()
                expect(l("#call-mute-label")).to_be_hidden();expect(l("#call-end .end-btn-text")).to_be_hidden()
                expect(l("#call-timer")).to_have_text(re.compile(r"^\d{2,}:\d{2}$"))
                if not mobile:
                    expect(l("#call-docked-profile")).to_be_visible()
                    expect(l("#profile-identity")).to_be_hidden()
                    expect(l("#call-docked-profile .summary-dock-identity")).to_be_visible()
                    expect(l("#call-docked-profile .side-pane-header")).to_have_count(0)
                    screenshot("summary-call")
                    act(summary);expect(l("#call-docked-profile")).to_be_hidden();boxes_close(r,inside(card))
                    expect(l("#profile-identity")).to_be_visible()
                    screenshot("call")
                    title=l("#call-title");title.focus()
                    p.keyboard.press("ArrowLeft");assert inside(card)["x"]<r["x"]
                    p.keyboard.press("Home");boxes_close(r,inside(card))
                    # Drag to corners and retain manually positioned viewport location
                    # while toggling independent Summary.
                    grip=card.locator(".call-identity-text")
                    for x,y in ((w-1,h-1),(0,h-1),(0,0),(w-1,0)):
                        g=grip.bounding_box()
                        p.mouse.move(g["x"]+8,g["y"]+8);p.mouse.down();p.mouse.move(x,y,steps=8);p.mouse.up()
                        inside(card)
                        for button in (l("#call-mute"),l("#call-end")):
                            assert button.evaluate("(el)=>{const r=el.getBoundingClientRect();return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))}"),(x,y)
                    title.focus();p.keyboard.press("Home");boxes_close(r,inside(card))
                    g=grip.bounding_box();p.mouse.move(g["x"]+8,g["y"]+8);p.mouse.down();p.mouse.move(w-1,h-1,steps=8);p.mouse.up()
                    moved=inside(card)
                    act(summary);expect(l("#call-docked-profile")).to_be_visible();boxes_close(moved,inside(card))
                    screenshot("summary-card-moved")
                    l("#call-docked-profile").get_by_role("tab",name="Customize").press("Escape")
                    expect(l("#call-docked-profile")).to_be_hidden();expect(summary).to_be_focused()
                    boxes_close(moved,inside(card))
                    title.focus();p.keyboard.press("Home")
                else:
                    act(summary);expect(l("#mobile-profile")).to_be_visible()
                    l("#mobile-profile").get_by_role("button",name="Close",exact=True).click()
                    expect(l("#mobile-profile")).to_be_hidden();inside(card)
                    screenshot("call")
                # More has the real optional controls, not a fourth header shortcut.
                act(more.locator("summary"));expect(l("#call-options-toggle")).to_be_visible()
                act(l("#call-options-toggle"))
                inside(more.locator(".theme-options"))
                for control in ("#call-video","#call-cc","#live-transcript","#call-minimize","[data-audio=call-output]"):
                    expect(more.locator(control)).to_be_visible();inside(more.locator(control))
                screenshot("more-call-options")
                l("#call-cc").press("Escape")
                expect(l("#call-options-toggle")).to_be_focused();expect(l("#call-cc")).to_be_hidden()
                l("#call-options-toggle").press("Escape");expect(more.locator("summary")).to_be_focused()
                expect(more.locator(".theme-options")).to_be_hidden()
                act(l("#call-mute"));expect(l("#call-mute")).to_have_attribute("aria-pressed","true")
                expect(l("#call-mute")).to_have_attribute("aria-label","Unmute")
                expect(l("#dot-mode-btn")).to_have_attribute("aria-label","TOD, call muted")
                ready(p,"!activeCall.device && fx.micStarts===fx.micStops")
                act(l("#call-end"));ready(p,"!activeCall")
                expect(l("#call-open")).to_have_attribute("aria-pressed","false")
                expect(l("#sidebar-call-dot")).to_have_attribute("hidden","")
                expect(l(".phone-tod-tab")).to_have_attribute("aria-label","TOD")
                expect(l(".phone-tod-call")).to_have_attribute("hidden","")
                expect(card).to_be_hidden()
                assert not errors and not blocked,(errors,blocked)
                print(f"PASS {w}x{h} {theme}: 3 header controls, accessible icon-only call controls and green active indicator, timer, independent Summary/drag, More options, mobile bounds, mute/end. Initial card {r}",flush=True)
                ctx.close()
            b.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":main()
