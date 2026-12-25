"""Signed-in startup navigation with real local HTTPS app and delayed status hydration."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import os
import secrets
from urllib.parse import parse_qs, urlsplit
import sqlite3
import ssl
import subprocess
import time

from playwright.sync_api import expect, sync_playwright

from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts, digest
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.guest_static import GuestStatic
from backend.unified_entry import UnifiedEntry
from tests.browser_workspace_entry import Quiet

ROOT = Path(__file__).resolve().parents[1]
HOLD_STATUS = """
const realFetch=window.fetch.bind(window);
window.fetch=(url,opts)=>{
    const result=realFetch(url,opts);
    const path=new URL(url,location.href).pathname;
    if(path==="/api/history" && sessionStorage.getItem("qa-delay-history")==="1"){
        sessionStorage.removeItem("qa-delay-history");
        return result.then(response=>new Promise(resolve=>{
            window.releaseBootHistory=()=>resolve(response);
        }));
    }
    if(path==="/api/status" && !window.bootStatusHeld) {
        window.bootStatusHeld=true;
        return result.then(response=>new Promise(resolve=>{
            window.releaseBootStatus=()=>resolve(response);
        }));
    }
    return result;
};
"""


def seed_session(server, context, origin, owner, name):
    token = secrets.token_hex(32)
    with sqlite3.connect(server.accounts.db) as db:
        db.execute("INSERT OR IGNORE INTO accounts VALUES(?,?,?,?,?,?)",
                   (owner, name + "@example.test", name, b"", b"", int(time.time())))
        db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),owner,int(time.time())+3600))
    context.add_cookies([{"name":"bot_session","value":token,"url":origin,"secure":True,"httpOnly":True}])
    return token


def run(entry_only=False):
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        tmp=Path(folder)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost",
                        "-keyout",str(tmp/"tls.key"),"-out",str(tmp/"tls.crt")],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(tmp/"tls.crt",tmp/"tls.key")
        server=ThreadingHTTPServer(("127.0.0.1",0),
                                  partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        server.accounts=Accounts(tmp/"data",lambda path:Chat(path,MockAdapter()))
        origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
        server.local_personal_keys=False
        server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=None,origin=origin)
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--no-sandbox"])
            for width,height in [(1363,936),(320,568)]:
                ctx=browser.new_context(viewport={"width":width,"height":height},ignore_https_errors=True,
                                        service_workers="block",is_mobile=width<600,has_touch=width<600,
                                        reduced_motion="reduce")
                denied=[]
                def routes(route):
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    denied.append(route.request.url);return route.abort()
                ctx.route("**/*",routes)
                ctx.add_init_script(HOLD_STATUS)
                owner=f"{width:032x}"
                seed_session(server,ctx,origin,owner,f"First{width}")
                workspace=server.accounts.workspace(owner)
                if entry_only:
                    # Observe the first settled workspace surface only. No account
                    # menus, chat history contents, or post-login features are opened.
                    p=ctx.new_page();p.set_default_timeout(15000)
                    cases=[(None,"","__draft__"),(None,"?thread=dot","dot"),
                           ("Dot","","dot"),("Dot","?view=new","__draft__"),
                           ("Chat","","__draft__")]
                    for pref,query,target in cases:
                        if pref:workspace.state.update_config({"ui_prefs_patch":{"workspace":pref}})
                        p.goto(origin+"/"+query,wait_until="domcontentloaded")
                        p.wait_for_function("() => typeof window.releaseBootStatus==='function'")
                        p.evaluate("window.releaseBootStatus()")
                        p.wait_for_function("() => chatReady")
                        assert p.evaluate("activeThreadId")==target, (pref,query,target)
                        expect(p.locator(".chat")).to_be_visible()
                        assert urlsplit(p.url).netloc==urlsplit(origin).netloc
                    assert not denied,denied
                    ctx.close();print(f"PASS {width}x{height}: fresh Chat, explicit TOD link, saved TOD, explicit new-chat override, saved Chat",flush=True)
                    continue
                marker=f"TOD history fixture {width}"
                workspace.turn(marker,thread_id="dot")
                state=workspace.state
                state.update_config({"ui_prefs_patch":{"workspace":"Space"}})
                thread=state.create_conversation("Private startup fixture")["id"]
                p=ctx.new_page()
                p.set_default_timeout(15000)
                def open_delayed(query=""):
                    p.goto(origin+"/"+query,wait_until="domcontentloaded")
                    p.wait_for_function("() => typeof window.releaseBootStatus === 'function'")
                    assert p.evaluate("!chatReady")

                def finish():
                    p.evaluate("window.releaseBootStatus()")
                    p.wait_for_function("() => chatReady")

                def go_plugins():
                    if width<600 and not p.locator("body").evaluate("e=>e.classList.contains('mobile-sidebar-open')"):
                        p.locator("#sidebar-toggle").click()
                    p.locator("#sidebar-plugins-btn").click()

                def back_to_chat():
                    if width<600:p.locator("#plugins-view-back").click()
                    else:p.locator("#new-chat-btn").click()

                # The reported production race, with a requested private link
                # plus another preferred startup view competing for selection.
                open_delayed("?thread="+thread)
                assert not p.locator("#dot-mode-btn").evaluate("e=>e.classList.contains('is-active')")
                go_plugins()
                view=p.locator("#plugins-view")
                expect(view).to_be_visible()
                browse=view.get_by_role("button",name="Browse all 6,900 recorded listings")
                expect(browse).to_be_visible(timeout=20000)
                browse.click()
                expect(view.get_by_role("button",name="Back to workspace tools")).to_be_visible()
                focus_before=p.evaluate("document.activeElement?.outerHTML")
                finish()
                expect(view).to_be_visible(timeout=3000)
                expect(view.get_by_role("button",name="Back to workspace tools")).to_be_visible()
                assert p.evaluate("document.activeElement?.outerHTML")==focus_before
                expect(p.locator(".chat")).to_be_hidden()
                expect(p.locator("#space-view")).to_be_hidden()
                assert p.evaluate("activeThreadId")== "__draft__"
                back_to_chat()
                expect(p.locator(".chat")).to_be_visible()
                assert p.evaluate("activeThreadId")== "__draft__"
                print(f"PASS {width}x{height}: immediate Plugins + Browse stays selected and Back returns to draft",flush=True)

                # Without a later UI action, a valid explicit private thread
                # wins over the stored preferred workspace and is URL-stable.
                open_delayed("?thread="+thread)
                finish()
                p.wait_for_function(f"() => activeThreadId === '{thread}'")
                expect(p.locator(".chat")).to_be_visible()
                expect(p.locator("#space-view")).to_be_hidden()
                assert parse_qs(urlsplit(p.url).query)=={"thread":[thread]}
                assert p.evaluate("document.body.classList.contains('chat-thread-mode')")
                print(f"PASS {width}x{height}: valid private deep link wins over Space preference",flush=True)

                # A conversation response can arrive after boot has already
                # selected that link. Later Plugins navigation must retain focus.
                p.evaluate("sessionStorage.setItem('qa-delay-history','1')")
                open_delayed("?thread="+thread)
                p.evaluate("window.releaseBootStatus()")
                p.wait_for_function("() => typeof window.releaseBootHistory === 'function'")
                assert p.evaluate("activeThreadId")==thread
                go_plugins()
                expect(view).to_be_visible()
                search=view.locator("#plugins-search")
                search.focus()
                p.evaluate("window.releaseBootHistory()")
                p.wait_for_function("() => chatReady")
                expect(view).to_be_visible()
                expect(search).to_be_focused()
                assert p.evaluate("activeThreadId")==thread
                print(f"PASS {width}x{height}: late history keeps newer Plugins view and search focus",flush=True)

                # A newer action inside TOD is not a view/thread change. An actual
                # history response is held until after the real header is used.
                more=p.locator("#assistant-menu summary")
                panel=p.locator("#assistant-action-options")
                message=p.locator("#message")
                def begin_tod_history():
                    if not view.is_visible():go_plugins()
                    expect(view).to_be_visible()
                    if width<600:
                        # The narrow full-page catalog has its own Back control.
                        p.locator("#plugins-view-back").tap()
                        p.locator("#sidebar-toggle").tap()
                    p.evaluate("""() => {
                        window.releaseBootHistory = undefined;
                        sessionStorage.setItem('qa-delay-history','1');
                    }""")
                    p.locator("#dot-mode-btn").click()
                    p.wait_for_function("() => typeof window.releaseBootHistory === 'function'")
                    assert p.evaluate("activeThreadId === 'dot'")
                    expect(more).to_be_visible()

                def finish_tod_history():
                    # switchThread finishes by refreshing and rendering Recents.
                    # Wait for that actual render, then sample focus on the next frame.
                    p.evaluate("""() => {
                        window.recentsRendered=false;
                        const observer=new MutationObserver(()=>{
                            observer.disconnect();
                            requestAnimationFrame(()=>{window.recentsRendered=true});
                        });
                        observer.observe(document.querySelector('#thread-list'),{childList:true});
                        window.releaseBootHistory();
                    }""")
                    p.wait_for_function("() => window.recentsRendered")
                    expect(p.locator("#conversation")).to_contain_text(marker)

                begin_tod_history()
                finish_tod_history()
                if width>=600:expect(message).to_be_focused()
                else:expect(message).not_to_be_focused()
                print(f"PASS {width}x{height}: untouched TOD keeps desktop autofocus/mobile keyboard policy",flush=True)

                begin_tod_history()
                if width<600:more.tap()
                else:more.click()
                expect(panel).to_be_visible()
                finish_tod_history()
                state_after=p.evaluate("""() => ({open:document.querySelector('#assistant-menu').open,
                    focus:document.activeElement.id || document.activeElement.tagName})""")
                assert state_after["open"] and state_after["focus"]!="message", state_after
                expect(more).to_be_focused()
                more.press("Escape")
                expect(panel).to_be_hidden()
                print(f"PASS {width}x{height}: selecting More during TOD history keeps it open and focused",flush=True)

                begin_tod_history()
                more.focus();more.press("Enter");p.keyboard.press("Tab")
                first_action=p.locator("#assistant-computer")
                expect(first_action).to_be_focused()
                finish_tod_history()
                expect(panel).to_be_visible()
                expect(first_action).to_be_focused()
                p.keyboard.press("Escape")
                expect(more).to_be_focused()
                print(f"PASS {width}x{height}: pending history preserves keyboard-selected More action",flush=True)

                # No explicit thread or subsequent navigation: persisted
                # startup preferences still apply; view=new always takes precedence.
                open_delayed()
                finish()
                expect(p.locator("#space-view")).to_be_visible()
                open_delayed("?view=new&thread="+thread)
                finish()
                expect(p.locator("#space-view")).to_be_hidden()
                expect(p.locator(".chat")).to_be_visible()
                assert p.evaluate("activeThreadId")== "__draft__"
                assert not urlsplit(p.url).query
                print(f"PASS {width}x{height}: saved workspace and explicit New Chat shortcut retain precedence",flush=True)

                # Another action after entering a non-chat surface, but before
                # initialization, must also win if that surface is closed again.
                open_delayed()
                go_plugins()
                back_to_chat()
                finish()
                expect(p.locator("#space-view")).to_be_hidden()
                expect(p.locator(".chat")).to_be_visible()

                # An actual cookie replacement during boot invalidates the
                # old document; releasing an already authorized response
                # cannot unlock it or paint a stale owner/chat.
                open_delayed("?thread="+thread)
                seed_session(server,ctx,origin,f"{width + 10000:032x}",f"Second{width}")
                p.evaluate("void request('/api/session').catch(()=>{})")
                recovery=p.locator("#workspace-session-recovery")
                expect(recovery).to_be_visible()
                p.evaluate("window.releaseBootStatus()")
                expect(p.locator("#sidebar")).to_be_hidden()
                assert p.evaluate("workspaceSessionBlocked && !chatReady")
                open_delayed("?thread="+thread)
                finish()
                assert p.evaluate("window.account.name") == f"Second{width}"
                assert p.evaluate("activeThreadId") == "__draft__"
                assert not urlsplit(p.url).query
                expect(p.locator("body")).not_to_contain_text("Private startup fixture")
                print(f"PASS {width}x{height}: owner replacement locks old boot and rejects wrong-owner private link",flush=True)
                assert not denied,denied
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()


if __name__=="__main__":
    run(entry_only=os.environ.get("OXYGEN_QA_ENTRY_ONLY")=="1")
