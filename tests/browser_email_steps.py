"""Guest-chosen own email: no lookup, provider request or password on step one."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from tests.browser_auth_reset import FILES, ORIGIN
def run():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"))
        for signup in (False,True):
            ctx=browser.new_context(service_workers="block");writes=[]
            def route(req):
                u=urlsplit(req.request.url)
                if req.request.method!="GET": writes.append(u.path);return req.abort()
                if u.netloc!="oxygen.example":return req.abort()
                if u.path=="/auth/firebase/bridge.mjs":
                    stub="export function createOxygenFirebaseBridge(){return {login:async()=>{window.lastAction='login';throw Error('fixture')}, signup:async()=>{window.lastAction='signup';throw Error('fixture')},resetPassword:async()=>{},cancelVerification:async()=>{}}}"
                    return req.fulfill(content_type="text/javascript",body=stub)
                if u.path in FILES:
                    mime,data=FILES[u.path];return req.fulfill(content_type=mime,body=data)
                return req.abort()
            ctx.route("**/*",route)
            page=ctx.new_page()
            page.add_init_script("sessionStorage.setItem('oxygen.auth.method.v1',JSON.stringify({method:'email',signup:"+str(signup).lower()+",expiresAt:Date.now()+60000}))")
            page.goto(ORIGIN+"/auth/firebase/login"+("#signup" if signup else ""))
            email=page.get_by_label("Email address");pwd=page.get_by_label("ChatTPG password",exact=True)
            expect(email).to_be_focused();expect(pwd).to_be_hidden();expect(pwd).to_be_disabled()
            email.fill("wrong");email.press("Enter");expect(pwd).to_be_hidden()
            email.fill("first@example.test");email.press("Enter");expect(pwd).to_be_focused()
            expect(page.locator("#auth-password-help")).to_be_visible()
            pwd.fill("fixture-only");page.get_by_role("button",name="Change email").click()
            expect(email).to_be_editable();expect(pwd).to_have_value("");expect(pwd).to_be_hidden()
            email.fill("second@example.test");email.press("Enter");expect(email).not_to_be_editable()
            assert writes==[] and page.evaluate("window.lastAction??null") is None
            assert "second@example.test" not in page.url and page.evaluate("sessionStorage.length")==0
            pwd.fill("fixture-only");pwd.press("Enter")
            page.wait_for_function("window.lastAction === "+("'signup'" if signup else "'login'"))
            expect(pwd).to_have_value("");assert writes==[]
            ctx.close();print("PASS own guest email first, edits and "+("new signup" if signup else "existing login"),flush=True)
        browser.close()
if __name__=="__main__":run()
