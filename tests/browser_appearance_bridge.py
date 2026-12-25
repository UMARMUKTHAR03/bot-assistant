"""Delayed application first paint + browser-only theme continuity, synthetic HTTPS accounts."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit
import json, os, ssl, subprocess, time

from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.guest_static import GuestStatic
from backend.unified_entry import UnifiedEntry
from backend.unified_runtime import auth_art_pages
from tests.browser_workspace_entry import Quiet
from tests.browser_workspace_boot_navigation import seed_session
from tests.browser_protected_auth import BRIDGE

ROOT=Path(__file__).resolve().parents[1]
UI=ROOT/"guest/unified-auth-ui"
OBSERVE="""window.appearancePaint=[];
new PerformanceObserver(list=>{for(const item of list.getEntries()){
 const root=document.documentElement,s=getComputedStyle(root);
 appearancePaint.push({name:item.name,theme:root.dataset.theme,authTheme:root.dataset.authTheme,bg:s.backgroundColor,scheme:s.colorScheme});
}}).observe({type:"paint",buffered:true});
"""
def assert_theme(p,theme,paint=False):
    expect(p.locator("html")).to_have_attribute("data-theme",theme)
    expected_dark=theme in ("dark","black")
    scheme="dark" if expected_dark else "light"
    p.wait_for_function("(scheme)=>getComputedStyle(document.documentElement).colorScheme===scheme",arg=scheme)
    if theme in ("system","light","black"):
        # Workspace's existing light shell is #f7f8fa and chat canvas white;
        # guest/auth root canvas is pure white. Preserve this own palette.
        background=("rgb(0, 0, 0)" if theme=="black" else
                    "rgb(247, 248, 250)" if urlsplit(p.url).path=="/" else "rgb(255, 255, 255)")
        p.wait_for_function("(bg)=>getComputedStyle(document.documentElement).backgroundColor===bg",arg=background)
        if urlsplit(p.url).path=="/":
            expect(p.locator(".chat")).to_have_css("background-color","rgb(0, 0, 0)" if theme=="black" else "rgb(255, 255, 255)")
    if paint:
        # The owned QR page deliberately disallows unsafe-eval. Poll via
        # debugger evaluation of a function, never relax the page's CSP.
        for _ in range(60):
            records=p.evaluate("()=>window.appearancePaint")
            if any(record["name"]=="first-contentful-paint" for record in records):break
            time.sleep(.1)
        else:raise AssertionError("No recorded application first-contentful-paint")
        assert all(record["theme"]==theme and record["scheme"]==scheme for record in records),records
        if theme in ("system","light","black"):assert all(record["bg"]==background for record in records),records
        print(f"PAINT {urlsplit(p.url).path} {theme}: {records}",flush=True)

def run():
    assert (ROOT/"guest/public-preview/appearance-bootstrap.js").read_bytes()==(ROOT/"web/js/appearance-bootstrap.js").read_bytes()
    with TemporaryDirectory() as folder,sync_playwright() as pw:
        tmp=Path(folder)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-keyout",str(tmp/"key"),"-out",str(tmp/"cert")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(tmp/"cert",tmp/"key")
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        server.accounts=Accounts(tmp/"data",lambda path:Chat(path,MockAdapter()))
        origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
        pages=auth_art_pages(UI)
        for path,name,kind in [("/auth/firebase/login","login.html","text/html"),("/auth/firebase/login.js","login.mjs","text/javascript"),("/auth/firebase/flow.mjs","native-firebase-flow.mjs","text/javascript"),("/auth/qr/approve","qr-approve.html","text/html"),("/auth/qr/approve.js","qr-approve.mjs","text/javascript")]:
            pages[path]=(kind,(UI/name).read_bytes())
        pages["/auth/firebase/bridge.mjs"]=("text/javascript",BRIDGE.encode())
        pages["/auth/firebase/config"]=("application/json",json.dumps({"enabled":True,"expectedOrigin":origin,"signupEnabled":True,"googleEnabled":True,"qrEnabled":True}).encode())
        server.local_personal_keys=False
        server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=None,origin=origin,pages=pages)
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),args=["--no-sandbox"])
            for w,h in ((1363,936),(390,844)):
                if os.getenv("OXYGEN_APPEARANCE_WIDTH") and w!=int(os.environ["OXYGEN_APPEARANCE_WIDTH"]):continue
                c=b.new_context(viewport={"width":w,"height":h},ignore_https_errors=True,service_workers="block",has_touch=w<500,is_mobile=w<500,color_scheme="dark")
                denied=[]
                delayed={"/oxygen-app/scripts/settings.js","/auth/firebase/login.js","/auth/qr/approve.js","/call.js"}
                def route(r):
                    u=urlsplit(r.request.url)
                    if u.netloc!=urlsplit(origin).netloc:denied.append(u.netloc);return r.abort()
                    if u.path in delayed:time.sleep(.8)
                    return r.continue_()
                c.route("**/*",route);c.add_init_script(OBSERVE)
                guest=c.new_page();guest.goto(origin+"/oxygen-app/#?panel=settings")
                expect(guest.locator("#guest-theme")).to_be_visible()
                assert_theme(guest,"light",paint=True)
                auth=c.new_page()
                for choice in ("black","light","dark","system","black"):
                    guest.locator("#guest-theme").select_option(choice)
                    guest.reload();assert_theme(guest,choice,paint=True)
                    expect(guest.locator("#guest-theme")).to_have_value(choice)
                    auth.goto(origin+"/auth/firebase/login");assert_theme(auth,choice,paint=True)
                    expect(auth.locator("html")).to_have_attribute("data-auth-theme",choice)
                    expect(auth.locator("#auth-email")).to_be_visible()
                # This is an owned intermediate route even without a valid ticket;
                # checking its first paint does not approve any device or account.
                approval=c.new_page();approval.goto(origin+"/auth/qr/approve")
                assert_theme(approval,"black",paint=True);approval.close()
                # Two independent synthetic account owners with different saved prefs.
                owner=f"{w:032x}";seed_session(server,c,origin,owner,f"ThemeA{w}")
                server.accounts.workspace(owner).state.update_config({"ui_prefs_patch":{"theme":"light","nickname":"Owner A","background":"#ffffff","foreground":"#14171a"}})
                workspace=c.new_page();workspace.goto(origin+"/")
                workspace.wait_for_function("()=>typeof chatReady!=='undefined'&&chatReady")
                assert_theme(workspace,"black",paint=True)
                assert workspace.evaluate("async()=>JSON.parse((await request('/api/settings')).config.ui_prefs).theme")=="light"
                assert workspace.evaluate("async()=>JSON.parse((await request('/api/settings')).config.ui_prefs).background")=="#ffffff"
                workspace.evaluate("showPreferences('appearance')")
                with workspace.expect_response(lambda r:r.url==origin+"/api/settings" and r.request.method=="POST"):
                    workspace.locator(".theme-samples button[data-mode='dark']").click()
                workspace.wait_for_function("()=>window.chatTPGAppearance.get()==='dark'&&window.prefs.theme==='dark'")
                assert_theme(workspace,"dark");assert_theme(guest,"dark");assert_theme(auth,"dark")
                expect(guest.locator("#guest-theme")).to_have_value("dark")
                # Navigating back into the guest does not leak or mutate account data.
                workspace.evaluate("async()=>{await prefQueue;}")
                with workspace.expect_response(lambda r:r.url==origin+"/auth/logout" and r.request.method=="POST",timeout=30000) as logout:
                    workspace.evaluate("void logoutAccount()")
                assert logout.value.ok
                expect(workspace).to_have_url(origin+"/oxygen-app/",timeout=30000)
                assert_theme(workspace,"dark",paint=True)
                assert not any(cookie["name"]=="bot_session" for cookie in c.cookies())
                guest.locator("#guest-theme").select_option("system")
                assert_theme(auth,"system")
                other=f"{w+10000:032x}";seed_session(server,c,origin,other,f"ThemeB{w}")
                server.accounts.workspace(other).state.update_config({"ui_prefs_patch":{"theme":"black","nickname":"Owner B","background":"#000000","foreground":"#eeeeee"}})
                workspace.goto(origin+"/");workspace.wait_for_function("()=>typeof chatReady!=='undefined'&&chatReady")
                assert_theme(workspace,"system",paint=True)
                assert workspace.evaluate("async()=>JSON.parse((await request('/api/settings')).config.ui_prefs).theme")=="black"
                assert workspace.evaluate("async()=>JSON.parse((await request('/api/settings')).config.ui_prefs).nickname")=="Owner B"
                assert workspace.evaluate("async()=>JSON.parse((await request('/api/settings')).config.ui_prefs).background")=="#000000"
                assert not denied,denied
                c.close()
                print(f"PASS {w}x{h}: first paint guest/auth/workspace with held scripts, four modes, both directions/storage, real logout and separate account preference",flush=True)
            c=b.new_context(ignore_https_errors=True,service_workers="block")
            c.add_init_script("localStorage.setItem('oxygen-preview-theme','not-an-appearance');")
            p=c.new_page();p.goto(origin+"/oxygen-app/#?panel=settings");assert_theme(p,"light");c.close()
            c=b.new_context(ignore_https_errors=True,service_workers="block")
            c.add_init_script("""const get=Storage.prototype.getItem,set=Storage.prototype.setItem;Storage.prototype.getItem=function(k){if(k==='oxygen-preview-theme')throw new Error('blocked');return get.call(this,k)};Storage.prototype.setItem=function(k,v){if(k==='oxygen-preview-theme')throw new Error('blocked');return set.call(this,k,v)};""")
            p=c.new_page();p.goto(origin+"/oxygen-app/#?panel=settings");assert_theme(p,"light")
            p.locator("#guest-theme").select_option("black");assert_theme(p,"black");p.reload();assert_theme(p,"light")
            c.close();b.close()
            print("PASS invalid or unavailable storage safely defaults; current-tab manual selection remains possible",flush=True)
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
