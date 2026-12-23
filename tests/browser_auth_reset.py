"""Reset button on the actual hosted login form, with local-only, simulated Firebase; no email delivery."""
import json, os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
UI=ROOT/"guest/unified-auth-ui"
ORIGIN="https://oxygen.example"
BRIDGE="""import {nativeFirebaseFlow} from '/auth/firebase/flow.mjs';
  export function createOxygenFirebaseBridge(config) {
    return nativeFirebaseFlow({...config,auth:{},sdk:{
      sendPasswordResetEmail:async()=>{window.providerCalls=(window.providerCalls??0)+1;}
    },location:window.location,request:()=>{throw Error('No backend call expected');}});
  }"""
FILES={
  "/auth/firebase/login":("text/html",(UI/"login.html").read_bytes()),
  "/auth/firebase/login.js":("text/javascript",(UI/"login.mjs").read_bytes()),
  "/auth/firebase/flow.mjs":("text/javascript",(UI/"native-firebase-flow.mjs").read_bytes()),
  "/auth/firebase/bridge.mjs":("text/javascript",BRIDGE),
  "/auth/firebase/config":("application/json",json.dumps({"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True})),
  "/login.css":("text/css",(ROOT/"web/css/login.css").read_bytes())
}

def run():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),args=["--no-sandbox"])
        for width in (390,1280):
            context=browser.new_context(viewport={"width":width,"height":850},service_workers="block")
            def route(r):
                u=urlsplit(r.request.url)
                if u.scheme=="https" and u.netloc=="oxygen.example" and u.path in FILES:
                    mime,data=FILES[u.path]
                    return r.fulfill(content_type=mime,body=data)
                return r.abort()
            context.route("**/*",route)
            page=context.new_page()
            page.clock.install()
            page.goto(ORIGIN+"/auth/firebase/login")
            btn=page.locator("#reset-password")
            expect(btn).to_be_visible()
            page.get_by_label("Email address").fill("synthetic@example.test")
            btn.click()
            expect(btn).to_be_visible()
            expect(btn).to_be_disabled()
            expect(btn).to_contain_text("Request again in")
            expect(page.locator("#status")).to_contain_text("If an eligible account exists")
            page.clock.fast_forward(61_000)
            expect(btn).to_be_enabled()
            expect(btn).to_have_text("Forgot password?")
            assert page.evaluate("window.providerCalls")==1
            context.close()
        browser.close()

if __name__=="__main__":
    run()
    print("PASS: reset stays visible with cooldown and re-enables at 390px and 1280px; synthetic provider.")
