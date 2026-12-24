"""Actual Chromium AX and keyboard/hover coverage for TOD's disclosure (not an ARIA menu).
Disposable local accounts and synthetic microphone only; protected actions are cancelled.
"""
from functools import partial
import os,secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import MEDIA,Quiet,ready
from tests.browser_tod_background_call import CAPTURE

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height,touch in [(1363,936,False),(500,744,True),(390,844,True),(320,568,True)]:
                ctx=browser.new_context(viewport={"width":width,"height":height},is_mobile=touch,has_touch=touch,service_workers="block",reduced_motion="reduce")
                errors,external=[],[]
                def route(req):
                    if req.request.url.startswith(origin+"/"):return req.continue_()
                    external.append(req.request.url);return req.abort()
                ctx.route("**/*",route);ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"TOD AX fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)}).ok
                page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
                page.on("dialog",lambda d:d.accept() if d.message.startswith("Keep this TOD call") else d.dismiss())
                page.goto(origin,wait_until="domcontentloaded")
                ready(page,"window.account && !input.disabled && micConfig?.ready && profile?.name")
                page.evaluate(CAPTURE);l=page.locator
                act=(lambda control:control.tap()) if touch else (lambda control:control.click())
                if touch:act(l("#sidebar-toggle"))
                act(l("#dot-mode-btn"));ready(page,"activeThreadId==='dot' && !input.disabled")
                cdp=ctx.new_cdp_session(page);cdp.send("Accessibility.enable")
                root=cdp.send("DOM.getDocument")["root"]["nodeId"]
                def ax(selector):
                    did=cdp.send("DOM.querySelector",{"nodeId":root,"selector":selector})["nodeId"]
                    assert did,selector
                    bid=cdp.send("DOM.describeNode",{"nodeId":did})["node"]["backendNodeId"]
                    tree=cdp.send("Accessibility.getFullAXTree")["nodes"]
                    return next((node for node in tree if node.get("backendDOMNodeId")==bid and not node.get("ignored")),None)
                def exposed(selector,name,role="button",expanded=None):
                    node=ax(selector)
                    assert node and node.get("name",{}).get("value")==name,(selector,node)
                    assert node["role"]["value"] in ((role,) if isinstance(role,str) else role),node
                    props={p["name"]:p["value"].get("value") for p in node.get("properties",[])}
                    if node["role"]["value"] in ("button","DisclosureTriangle"):
                        assert props.get("focusable") is True,node
                    if expanded is not None: assert props.get("expanded") is expanded,node
                def hidden_ax(selector):assert ax(selector) is None,(selector,ax(selector))
                def inside(el):
                    r=el.bounding_box()
                    assert r and r["x"]>=-.5 and r["y"]>=-.5 and r["x"]+r["width"]<=width+.5 and r["y"]+r["height"]<=height+.5,r
                    return r
                def tab():page.keyboard.press("Tab")
                more=l("#assistant-menu");trigger=more.locator("summary");panel=more.locator(".theme-options")
                adv=l("#assistant-advanced-toggle");group=l("#assistant-menu-advanced")
                call=l("#call-open")
                computer=l("#assistant-computer");pause=l("#pause-action")
                reboot=group.get_by_role("button",name="Reboot assistant")
                delete=group.get_by_role("button",name="Delete assistant data")
                opt=l("#call-options-toggle");controls=l("#dot-call-secondary-menu")
                expect(trigger).to_have_attribute("aria-controls","assistant-action-options")
                exposed("#assistant-menu summary","More assistant actions",("DisclosureTriangle","button"),False)
                hidden_ax("#assistant-computer");hidden_ax("#pause-action");hidden_ax("#assistant-advanced-toggle")
                trigger.focus();trigger.press("Enter");expect(panel).to_be_visible()
                initial_bounds=inside(panel)
                exposed("#assistant-menu summary","More assistant actions",("DisclosureTriangle","button"),True)
                exposed("#assistant-action-options","Assistant actions","group")
                exposed("#assistant-computer","TOD browser");exposed("#pause-action","Pause")
                exposed("#assistant-advanced-toggle","Advanced",expanded=False)
                hidden_ax("#assistant-menu-advanced")
                for target in (computer,pause,adv,call):
                    tab();expect(target).to_be_focused()
                expect(panel).to_be_hidden();expect(call).to_be_focused()
                hidden_ax("#assistant-computer");hidden_ax("#pause-action")
                # Space opens native summary, normal Tab/Shift+Tab can enter
                # and leave; no focus trap and no stale popover.
                trigger.focus();trigger.press("Space");expect(panel).to_be_visible()
                tab();expect(computer).to_be_focused()
                page.keyboard.press("Shift+Tab");expect(trigger).to_be_focused()
                page.keyboard.press("Shift+Tab");expect(panel).to_be_hidden()
                assert page.evaluate("!document.querySelector('#assistant-menu').contains(document.activeElement)")
                # Keyboard Advance disclosure, tab order, AX group and escape.
                trigger.focus();trigger.press("Enter");adv.focus();adv.press("Space")
                expect(adv).to_have_attribute("aria-expanded","true");expect(group).to_be_visible()
                exposed("#assistant-advanced-toggle","Advanced",expanded=True)
                exposed("#assistant-menu-advanced","Advanced","group")
                exposed("#assistant-menu-advanced button:first-child","Reboot assistant")
                exposed("#assistant-menu-advanced button:last-child","Delete assistant data")
                parent=inside(panel);sub=inside(group)
                if touch:assert sub["y"]>parent["y"],(sub,parent)
                else:
                    side=panel.get_attribute("data-submenu-side")
                    assert side in ("left","right")
                    if side=="left":
                        assert sub["x"]+sub["width"]<=parent["x"]+.5,(sub,parent)
                        assert adv.locator(".menu-chevron").evaluate("(el)=>getComputedStyle(el).transform").startswith("matrix(-1"),side
                    else:assert sub["x"]>=parent["x"]+parent["width"]-.5,(sub,parent)
                tab();expect(reboot).to_be_focused();tab();expect(delete).to_be_focused()
                page.keyboard.press("Escape");expect(adv).to_be_focused();expect(group).to_be_hidden();hidden_ax("#assistant-menu-advanced")
                page.keyboard.press("Escape");expect(trigger).to_be_focused();expect(panel).to_be_hidden()
                # Real confirmation dialogs remain protected; keyboard opens,
                # cancels instead of submitting a destructive request.
                for target,title in [(reboot,"Reboot assistant session"),(delete,"Delete saved assistant data")]:
                    trigger.press("Enter");adv.focus();adv.press("Enter");target.focus();target.press("Enter")
                    dlg=page.get_by_role("dialog",name=title)
                    expect(dlg).to_be_visible()
                    if title=="Delete saved assistant data":expect(dlg.locator("#assistant-edit")).to_have_value("")
                    dlg.locator("#assistant-dialog-close").click();expect(dlg).to_be_hidden()
                if touch:
                    act(trigger);act(adv);expect(group).to_be_visible()
                    act(adv);expect(group).to_be_hidden();act(trigger);expect(panel).to_be_hidden()
                else:
                    trigger.click()
                    adv.hover();expect(group).to_be_visible()
                    reboot.hover();expect(group).to_be_visible()
                    page.mouse.move(12,height-12)
                    expect(group).to_be_hidden(timeout=1800)
                    adv.hover();expect(group).to_be_visible()
                    adv.click();expect(group).to_be_visible()
                    adv.click();expect(group).to_be_hidden()
                    trigger.click();expect(panel).to_be_hidden()
                assert page.evaluate("!assistantPaused && profile.name==='TOD'")
                # Active call keeps the same three primary controls, semantic
                # submenu buttons, and actual owner-scoped session.
                act(call);ready(page,"activeCall?.connected && activeCall.background")
                session=page.evaluate("activeCall.id")
                expect(l(".header-actions > :visible")).to_have_count(3)
                trigger.focus();trigger.press("Enter");expect(panel).to_be_visible()
                exposed("#call-options-toggle","Call options",expanded=False)
                hidden_ax("#dot-call-secondary-menu")
                opt.focus();opt.press("Enter");expect(controls).to_be_visible()
                exposed("#call-options-toggle","Call options",expanded=True)
                exposed("#dot-call-secondary-menu","Call options","group")
                for selector,name in [("#call-video","Share camera or screen"),("#call-cc","Live captions"),("#live-transcript","Call transcript"),("#call-minimize","Minimize call"),("[data-audio=call-output]","Audio output")]:
                    exposed(selector,name)
                    inside(l(selector))
                if not touch:
                    adv.hover()
                    expect(adv).to_have_attribute("aria-expanded","false")
                    expect(controls).to_be_visible()
                adv.focus();adv.press("Space")
                expect(group).to_be_visible();expect(controls).to_be_hidden()
                expect(opt).to_have_attribute("aria-expanded","false");hidden_ax("#dot-call-secondary-menu")
                opt.focus();opt.press("Enter");expect(group).to_be_hidden()
                expect(controls).to_be_visible();expect(adv).to_have_attribute("aria-expanded","false")
                l("#call-cc").focus();page.keyboard.press("Escape")
                expect(opt).to_be_focused();expect(controls).to_be_hidden()
                page.keyboard.press("Escape");expect(trigger).to_be_focused();expect(panel).to_be_hidden()
                trigger.press("Enter");opt.focus();opt.press("Enter");adv.focus();tab()
                expect(call).to_be_focused();expect(panel).to_be_hidden()
                assert page.evaluate("(session)=>activeCall.id===session && activeCall.connected",session)
                assert page.evaluate("fx.micStarts===1 && fx.micStops===0")
                # Do not close the account before the end-record response.
                with page.expect_response(lambda response:response.url==origin+"/api/call-end"):
                    act(l("#call-end"))
                ready(page,"!activeCall && fx.micStarts===fx.micStops")
                assert not errors and not external,(errors,external)
                print(f"PASS {width}x{height}: real CDP AX names/roles/expanded/groups, keyboard Tab/Shift+Tab/Space/Enter/Escape, focus-leave dismissal, nested option exclusivity, confirmation cancellation, pointer/touch, stable active call; idle panel {initial_bounds}",flush=True)
                ctx.close()
            browser.close()
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
