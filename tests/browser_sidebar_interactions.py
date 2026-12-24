"""Real signed-in sidebar with synthetic accounts, desktop pointer and phone touch.
No real accounts, provider calls or claims of physical-device/reference parity.
"""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import os, secrets
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet

def run():
    expect.set_options(timeout=15000)
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking","--no-sandbox"])
        try:
            viewports=[(1363,936,False),(390,844,True),(320,568,True)]
            selected=os.getenv("OXYGEN_SIDEBAR_VIEWPORT")
            if selected:viewports=[v for v in viewports if str(v[0])==selected]
            for w,h,touch in viewports:
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",reduced_motion="reduce")
                off_origin=[]
                def route(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    off_origin.append(r.request.url);return r.abort()
                ctx.route("**/*",route)
                def post(path,**data):
                    r=ctx.request.post(origin+path,data=data,headers={"Origin":origin});assert r.ok,r.text()
                    return r.json()
                post("/auth/register",name="Sidebar fixture",email=f"side{w}@example.test",password=secrets.token_urlsafe(20))
                for name in ["Alpha","Beta"]:post("/api/conversations",action="project-create",name=name)
                for name in ["First thread","Second thread"]:post("/api/conversations",action="create",title=name)
                page=ctx.new_page();page.set_default_timeout(30000);page.set_default_navigation_timeout(45000)
                errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(origin,wait_until="domcontentloaded")
                page.wait_for_function("() => window.account && !document.querySelector('#message').disabled && window.projectCatalog?.length===2")
                def act(locator):locator.tap() if touch else locator.click()
                def sidebar():
                    if touch:
                        if not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
                            act(page.locator("#sidebar-toggle"))
                        drawer=page.locator("#sidebar")
                        # The fixture requests reduced motion; the drawer must
                        # respect that preference, not animate during the scroll.
                        expect(drawer).to_have_css("transition-duration","0s")
                        page.wait_for_function("() => document.querySelector('#sidebar').getBoundingClientRect().left === 0")
                sidebar()
                side=page.locator("#sidebar")
                footer=side.locator(".sidebar-footer"); recents=side.locator(".recents-section");projects=side.locator("#project-list")
                assert footer.evaluate("e=>getComputedStyle(e).borderTopWidth")== "0px"
                if not touch:
                    assert side.bounding_box()["width"]==260,side.bounding_box()
                    assert side.evaluate("e=>getComputedStyle(e).getPropertyValue('--sidebar-bg').trim()")=="#fafafa"
                a=recents.bounding_box();b=footer.bounding_box()
                assert a["y"]+a["height"]<=b["y"]+1,(a,b)
                for name,list_selector in [("projects","#project-list"),("recents","#thread-list")]:
                    trigger=side.locator(f"#{name}-toggle-btn"); listing=side.locator(list_selector)
                    expect(trigger).to_have_attribute("aria-expanded","true")
                    if not touch:
                        page.mouse.move(w-5,h-5)
                        assert trigger.locator("small").evaluate("e=>getComputedStyle(e).opacity")=="0"
                        trigger.hover()
                        expect(trigger.locator("small")).to_have_css("opacity","1")
                    act(trigger);expect(listing).to_be_hidden();expect(trigger).to_have_attribute("aria-expanded","false")
                    act(trigger);expect(listing).to_be_visible();expect(trigger).to_have_attribute("aria-expanded","true")
                more=side.locator("#sidebar-more-btn"); menu=page.locator("#sidebar-more-menu")
                if touch:act(more)
                else:more.hover()
                expect(menu).to_be_visible();expect(more).to_have_attribute("aria-expanded","true")
                assert menu.locator("button:visible").evaluate_all("bs=>bs.map(b=>b.getAttribute('aria-label')||b.textContent.trim())")==["Images","Sites","Scheduled","Maps (unavailable)","Deep research","Customize sidebar"]
                expect(menu.get_by_role("button",name="Maps (unavailable)")).to_be_disabled()
                box=menu.bounding_box();s=side.bounding_box()
                if touch:
                    opener=more.bounding_box()
                    assert box["y"]+box["height"]<=opener["y"] or box["y"]>=opener["y"]+opener["height"],(box,opener)
                if not touch:
                    assert box["x"]>=s["x"]+s["width"]-1,(box,s)
                    assert abs(box["width"]-188)<=1,box
                assert box["x"]>=0 and box["x"]+box["width"]<=w+1 and box["y"]>=0 and box["y"]+box["height"]<=h+1,box
                if not touch:
                    menu.locator("button:visible").first.hover();expect(menu).to_be_visible()
                    side.locator("#projects-toggle-btn").hover();expect(menu).to_be_hidden()
                    more.press("ArrowRight");expect(menu.locator("button:visible").first).to_be_focused()
                    page.keyboard.press("Escape");expect(menu).to_be_hidden();expect(more).to_be_focused()
                else:act(more);expect(menu).to_be_hidden()
                # Organize menu opens on click; nested group responds to hover/tap.
                org=side.locator("#recents-organize-btn");panel=page.locator("#organize-menu")
                act(org);expect(panel).to_be_visible()
                group=panel.locator("[data-organize-group='Filter by']")
                if touch:act(group)
                else:group.hover()
                sub=panel.locator("#organize-submenu-filter-by")
                expect(sub).to_be_visible();expect(group).to_have_attribute("aria-expanded","true")
                if not touch:
                    a=panel.bounding_box();b=sub.bounding_box();assert b["x"]>=a["x"]+a["width"]-1,(a,b)
                expect(sub.locator('[data-filter="all"]')).to_have_attribute("aria-pressed","true")
                if not touch:
                    sub.locator('[data-filter="all"]').focus()
                    page.keyboard.press("ArrowDown");expect(sub.locator('[data-filter="pinned"]')).to_be_focused()
                    page.keyboard.press("Escape");expect(sub).to_be_hidden();expect(group).to_be_focused();expect(panel).to_be_visible()
                    page.keyboard.press("ArrowRight");expect(sub).to_be_visible();expect(sub.locator('[data-filter="all"]')).to_be_focused()
                act(sub.locator('[data-filter="all"]'));expect(panel).to_be_hidden()
                # Quick pin is a real saved action and three-dot remains click-only.
                row=side.locator(".thread-row").filter(has_text="First thread");pin=row.locator(".thread-pin-btn");dots=row.locator(".thread-more-btn")
                if not touch:
                    page.mouse.move(w-5,h-5);expect(pin).to_have_css("opacity","0");expect(dots).to_have_css("opacity","0")
                    row.hover();expect(pin).to_have_css("opacity","1");expect(dots).to_have_css("opacity","1")
                    expect(page.locator("#thread-context-menu")).to_be_hidden()
                act(pin);expect(row.locator(".thread-pin-btn")).to_have_attribute("aria-pressed","true")
                act(row.locator(".thread-pin-btn"));expect(row.locator(".thread-pin-btn")).to_have_attribute("aria-pressed","false")
                act(row.locator(".thread-more-btn"));threadmenu=page.locator("#thread-context-menu")
                expect(threadmenu).to_be_visible()
                if not touch:
                    first_action=threadmenu.locator("button:visible:enabled").first
                    expect(first_action).to_be_focused()
                    page.keyboard.press("ArrowDown");expect(threadmenu.locator("button:visible:enabled").nth(1)).to_be_focused()
                page.keyboard.press("Escape");expect(threadmenu).to_be_hidden()
                # Real manual project order persists in this account's browser.
                sorter=side.locator("#project-sort-btn")
                act(sorter);sortmenu=page.locator("#project-sort-menu")
                expect(sortmenu).to_be_visible()
                sortgroup=sortmenu.get_by_role("button",name="Sort chats by",exact=True)
                if touch:act(sortgroup)
                else:sortgroup.hover()
                sortsub=sortmenu.locator("#project-sort-submenu")
                expect(sortsub).to_be_visible()
                expect(sortsub.get_by_role("button",name="Last updated")).to_have_attribute("aria-pressed","true")
                if not touch:
                    a=sortmenu.bounding_box();b=sortsub.bounding_box();assert b["x"]>=a["x"]+a["width"]-1,(a,b)
                if not touch:
                    sortsub.get_by_role("button",name="Last updated").focus()
                    page.keyboard.press("ArrowDown");expect(sortsub.get_by_role("button",name="Manual order")).to_be_focused()
                    page.keyboard.press("Escape");expect(sortsub).to_be_hidden();expect(sortmenu).to_be_visible();expect(sortgroup).to_be_focused()
                    page.keyboard.press("ArrowRight");expect(sortsub).to_be_visible()
                act(sortsub.get_by_role("button",name="Manual order"))
                before=projects.locator(".project-row .sidebar-item").all_text_contents()
                first=before[0].strip();act(projects.get_by_role("button",name="Move down "+first))
                after=projects.locator(".project-row .sidebar-item").all_text_contents()
                assert before==list(reversed(after)),(before,after)
                page.reload(wait_until="domcontentloaded");page.wait_for_function("() => window.projectCatalog?.length===2 && window.account");sidebar()
                assert projects.locator(".project-row .sidebar-item").all_text_contents()==after
                # Actual saved fixture rows overflow the recents region. The footer
                # must stay fixed and only fade when more history lies below.
                for i in range(26):post("/api/conversations",action="create",title=f"Saved fixture {i:02d}")
                page.reload(wait_until="domcontentloaded");page.wait_for_function("() => window.projectCatalog?.length===2 && window.account");sidebar()
                listing=side.locator("#thread-list")
                expect(listing.locator(".thread-row")).to_have_count(28)
                listing.evaluate("e=>e.scrollTop=0")
                expect(listing).to_have_class("thread-list has-scroll-fade")
                assert listing.evaluate("e=>getComputedStyle(e).maskImage.includes('linear-gradient')")
                a=listing.bounding_box();b=footer.bounding_box()
                assert a["height"]>= (44 if touch else 35),a
                assert a["y"]+a["height"]<=b["y"]+1,(a,b)
                usage=footer.get_by_role("button",name="Usage",exact=True);expect(usage).to_be_visible()
                evidence=os.getenv("OXYGEN_SIDEBAR_EVIDENCE")
                if evidence:page.screenshot(path=str(Path(evidence)/f"sidebar-history-{w}.png"))
                listing.evaluate("e=>e.scrollTop=e.scrollHeight")
                expect(listing).to_have_class("thread-list")
                end=footer.bounding_box()
                assert end==b,(b,end)
                act(usage);expect(page.locator("#full-settings-view")).to_be_visible()
                expect(page.locator('[data-settings-cat="storage"]')).to_have_attribute("aria-current","page")
                page.locator("#full-settings-back").click();sidebar()
                space=side.locator("#sidebar-space-btn");plus=side.locator(".sidebar-space-create")
                if not touch:
                    page.mouse.move(w-5,h-5);expect(plus).to_have_css("opacity","0");space.hover();expect(plus).to_have_css("opacity","1")
                act(plus);expect(page.locator("#space-view")).to_be_visible();expect(page.locator("dialog[open]")).to_be_visible()
                assert not errors,errors
                assert not off_origin,off_origin
                ctx.close()
                print(f"PASS {w}x{h}: sidebar footer, collapse state, hover/touch More and nested Organize, quick pin, persisted manual order, Space create",flush=True)
        finally:
            browser.close();server.shutdown();server.server_close()
if __name__=="__main__":run()
