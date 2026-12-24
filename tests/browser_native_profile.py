"""Native-inspired profile order/start-screen/voice controls using real preferences and browser UI."""
import json
import os
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from secrets import token_urlsafe
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet

VOICE_FIXTURE = """
window.previewed=[];
Object.defineProperty(speechSynthesis,"getVoices",{configurable:true,value:()=>[
 {voiceURI:"fixture:chat",name:"Chat fixture",lang:"en-GB",localService:true,default:false},
 {voiceURI:"fixture:dot",name:"Dot fixture",lang:"ta-IN",localService:true,default:false}
]});
Object.defineProperty(speechSynthesis,"speak",{configurable:true,value:utterance=>previewed.push(utterance.text)});
Object.defineProperty(window,"SpeechSynthesisUtterance",{configurable:true,value:class {constructor(text){this.text=text;}}});
"""

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for mobile in (False,True):
                ctx=browser.new_context(viewport={"width":390 if mobile else 1363,"height":844 if mobile else 936},
                                        has_touch=mobile,is_mobile=mobile,service_workers="block",reduced_motion="reduce")
                ctx.add_init_script(VOICE_FIXTURE)
                outside=[];errors=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    outside.append(route.request.url);route.abort()
                ctx.route("**/*",guard)
                def post(path,data):
                    response=ctx.request.post(origin+path,headers={"Origin":origin},data=data)
                    assert response.ok,(path,response.status,response.text())
                    return response.json()
                def prefs():
                    return json.loads(ctx.request.get(origin+"/api/settings").json()["config"]["ui_prefs"])
                post("/auth/register",{"name":"Profile fixture","email":f"profile-{mobile}@example.test","password":token_urlsafe(18)})
                def add(title):
                    return post("/api/tasks",{"action":"add","title":title,"prompt":"Fixture only","kind":"reminder","delayMinutes":60})["tasks"]
                old=add("Older scheduled fixture")[0]
                newer=next(t for t in add("Newer inactive fixture") if t["title"]=="Newer inactive fixture")
                post("/api/tasks",{"action":"toggle","id":newer["id"],"enabled":False})
                assert old["createdAt"]<=newer["createdAt"]
                post("/api/settings",{"ui_prefs":json.dumps({"voice":"fixture:dot"})}) # old shared voice
                p=ctx.new_page();p.set_default_timeout(7000);p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin)
                expect(p.locator("#message")).to_be_enabled()
                assert p.evaluate("prefs.voice===prefs.dotVoice && prefs.dotVoice==='fixture:dot'")
                def dot():
                    if mobile:
                        p.locator(".phone-tabs").get_by_role("button",name="TOD",exact=True).tap()
                    else:p.locator("#dot-mode-btn").click()
                dot()
                def profile():
                    if not p.get_by_role("tab",name="Activity",exact=True).is_visible():
                        p.locator("#profile-identity").click()
                    p.get_by_role("tab",name="Activity",exact=True).click()
                profile()
                order=p.get_by_label("Activity order");listing=p.get_by_role("region",name="Scheduled tasks")
                expect(listing.locator("[data-task-id]")).to_have_count(2)
                expect(listing.locator("[data-task-id]").first).to_contain_text("Older scheduled fixture")
                expect(listing.locator("h3")).to_have_text(["Scheduled","Paused"])
                expect(listing.locator(".profile-task-status")).to_have_text(["Scheduled","Paused"])
                assert p.evaluate("""() => {
                    const sample={enabled:false,lastRunAt:'2026-01-01T00:00:00Z',nextRunAt:'2026-01-01T00:00:00Z',intervalMinutes:0,runs:[{status:'Completed'}]};
                    return taskStatus(sample)==='Completed' && taskStatus({...sample,runs:[{status:'Failed'}]})==='Failed' &&
                           taskStatus({...sample,nextRunAt:'2027-01-01T00:00:00Z'})==='Paused';
                }""")
                order.select_option("recency")
                expect(listing.locator("[data-task-id]").first).to_contain_text("Newer inactive fixture")
                expect(order).to_be_enabled();assert prefs()["activityOrder"]=="recency"
                expect(listing.locator("h3")).to_have_count(0)
                if mobile: assert p.locator("#mobile-profile").evaluate("e=>e.open")
                # Start screen is a genuine workspace setting, not a duplicate summary action.
                if mobile:p.locator("#mobile-profile").get_by_role("button",name="Close").click()
                else:p.locator(".profile-tools").get_by_role("button",name="Close summary").click()
                if mobile:p.locator("#sidebar-toggle").click()
                p.locator("#settings-open").click()
                p.wait_for_function("() => !document.querySelector('#full-settings-view').hidden")
                p.get_by_label("Start screen").select_option("Dot")
                p.wait_for_function("() => prefs.workspace==='Dot'")
                assert prefs()["workspace"]=="Dot"
                p.reload()
                p.wait_for_function("() => (activeThreadId==='dot')")
                profile();expect(p.get_by_label("Activity order")).to_have_value("recency")
                expect(p.get_by_role("region",name="Scheduled tasks").locator("[data-task-id]").first).to_contain_text("Newer inactive fixture")
                if mobile:p.locator("#mobile-profile").get_by_role("button",name="Close").click()
                else:p.locator(".profile-tools").get_by_role("button",name="Close summary").click()
                if mobile:p.locator("#sidebar-toggle").click()
                p.locator("#settings-open").click()
                p.wait_for_function("() => (!document.querySelector('#full-settings-view').hidden)")
                if mobile:p.locator("#settings-category-picker").click()
                p.locator('[data-settings-cat="voice"]').click()
                for label,voice,uri in (("Chat voice","Chat fixture · en-GB","fixture:chat"),("TOD voice","Dot fixture · ta-IN","fixture:dot")):
                    p.get_by_role("button",name=label,exact=True).click()
                    dlg=p.get_by_role("dialog",name=label,exact=True)
                    expect(dlg.get_by_role("button",name=voice,exact=True)).to_be_visible()
                    dlg.get_by_role("button",name=voice,exact=True).click()
                    expect(dlg.get_by_role("button",name=voice,exact=True)).to_have_attribute("aria-pressed","true")
                    dlg.get_by_role("button",name="Done",exact=True).click()
                    expect(dlg).not_to_be_visible()
                    assert prefs()["voice" if label=="Chat voice" else "dotVoice"]==uri
                    if label=="Chat voice":assert prefs()["dotVoice"]=="fixture:dot" # migration preserves prior voice
                assert len(p.evaluate("previewed"))==2
                assert prefs()["voice"]=="fixture:chat" and prefs()["dotVoice"]=="fixture:dot"
                expect(p.get_by_role("button",name="Chat voice",exact=True)).to_contain_text("Chat fixture")
                expect(p.get_by_role("button",name="TOD voice",exact=True)).to_contain_text("Dot fixture")
                if mobile:
                    row=p.get_by_role("button",name="TOD voice",exact=True).locator("..")
                    assert row.evaluate("e=>e.getBoundingClientRect().width<=innerWidth && parseFloat(getComputedStyle(e).borderRadius)>0")
                if mobile:p.locator("#settings-category-picker").click()
                p.locator('[data-settings-cat="general"]').click()
                nick=p.get_by_label("Preferred nickname")
                expect(nick).to_be_visible()
                nick.fill("Fixture nickname")
                p.get_by_role("button",name="Save nickname").click()
                expect(p.get_by_text("Nickname saved.",exact=True)).to_be_visible()
                assert prefs()["nickname"]=="Fixture nickname"
                nick.fill("")
                p.get_by_role("button",name="Save nickname").click()
                expect(p.get_by_text("Default greeting restored.",exact=True)).to_be_visible()
                assert prefs()["nickname"]==""
                # A delayed pre-delete task snapshot must not reappear after the real
                # confirmed reset, including when a preference redraws Activity.
                p.locator("#full-settings-back").click()
                profile()
                expect(listing.locator("[data-task-id]")).to_have_count(2)
                p.evaluate("""async () => {
                    const baseRequest=request;
                    const previous=await baseRequest('/api/tasks');
                    window.delayedActivity={};
                    request=(path,options)=>path==='/api/tasks'&&!options
                        ? new Promise(resolve=>delayedActivity.release=()=>resolve(previous))
                        : baseRequest(path,options);
                }""")
                p.get_by_role("tab",name="Activity",exact=True).click()
                p.wait_for_function("() => (typeof delayedActivity.release==='function')")
                if mobile:p.locator("#mobile-profile").get_by_role("button",name="Close").click()
                else:p.locator(".profile-tools").get_by_role("button",name="Close summary").click()
                p.locator("#assistant-menu summary").click()
                p.locator("#assistant-menu").get_by_role("button",name="Advanced").click()
                p.locator("#assistant-menu").get_by_role("button",name="Delete assistant data").click()
                delete=p.get_by_role("dialog",name="Delete saved assistant data")
                expect(delete).to_be_visible()
                delete.locator("#assistant-edit").fill("DELETE")
                delete.get_by_role("button",name="Delete saved data").click()
                expect(delete).not_to_be_visible()
                assert ctx.request.get(origin+"/api/tasks").json()["tasks"]==[]
                p.evaluate("() => delayedActivity.release()")
                p.wait_for_timeout(120)
                p.evaluate("() => window.dispatchEvent(new Event('prefchange'))")
                expect(listing.locator("[data-task-id]")).to_have_count(0)
                assert p.evaluate("profileTaskData.length===0 && !document.querySelector('#profile-tab-activity').textContent.includes('Older scheduled fixture')")
                assert not outside and not errors,(outside,errors)
                ctx.close()
                print("PASS", "390×844 touch" if mobile else "1363×936 desktop", "status/recency and reload, real start screen, independent actual browser-voice preference/preview controls (fixture voices)")
            browser.close()
        finally:
            server.shutdown();server.server_close()
if __name__=="__main__":run()
