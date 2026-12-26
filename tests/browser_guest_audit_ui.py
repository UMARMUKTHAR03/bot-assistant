"""Focused audit acceptance, genuine guest routes with no real network."""
import os,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from tests.browser_auth_reset import FILES,ORIGIN,ROOT
from backend.guest_static import GuestStatic
APP=ORIGIN+"/oxygen-app/"
LOGIN=ORIGIN+"/auth/firebase/login"
BRIDGE="""export function createOxygenFirebaseBridge(){return {login:async()=>{},signup:async()=>{},googleLogin:async()=>{},cancelVerification:async()=>{},hasGoogleRedirect:()=>false,resetPassword:async()=>{}}}"""
def border_ratio(loc):
    return loc.evaluate("""e=>{
      const s=getComputedStyle(e),rgb=v=>{const c=document.createElement('canvas');c.width=c.height=1;
      const x=c.getContext('2d');x.fillStyle=v;x.fillRect(0,0,1,1);return [...x.getImageData(0,0,1,1).data].slice(0,3)};
      const l=v=>rgb(v).map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4).reduce((a,x,i)=>a+x*[.2126,.7152,.0722][i],0);
      const bg=s.backgroundColor==='rgba(0, 0, 0, 0)'?getComputedStyle(document.documentElement).backgroundColor:s.backgroundColor;
      const a=l(bg),b=l(s.borderTopColor);return (Math.max(a,b)+.05)/(Math.min(a,b)+.05)
    }""")
def run(groups):
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height in [(1440,900),(768,1024),(390,844),(320,568)]:
            c=b.new_context(viewport={"width":width,"height":height},has_touch=width<600,is_mobile=width<600,device_scale_factor=1,service_workers="block")
            denied=[];errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc!="oxygen.example" or r.request.method!="GET":
                    denied.append(u.path);return r.abort()
                if u.path.startswith("/oxygen-app/"):
                    key=u.path[len("/oxygen-app/"):] or "index.html"
                    if key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(body=body,content_type=mime)
                if u.path=="/auth/firebase/config":return r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True,"googleEnabled":True,"qrEnabled":True})
                if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path=="/auth/firebase/art/google-g.png":return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art/google-g.png",content_type="image/png")
                if u.path in FILES:
                    mime,body=FILES[u.path];return r.fulfill(body=body,content_type=mime)
                return r.abort()
            c.route("**/*",route);p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
            def home(theme="light",lang="en"):
                p.goto(APP);p.evaluate("([theme,lang])=>{localStorage.setItem('oxygen-preview-theme',theme);localStorage.setItem('oxygen-preview-interface-language',lang)}",[theme,lang]);p.reload()
                expect(p.locator("#prompt")).to_be_visible();expect(p.locator("html")).to_have_attribute("lang",lang)
            if "contrast" in groups:
                for mode in ["light","dark","black"]:
                    home(mode)
                    check_sels = ("#composer","#starter","#demo-account-actions a:last-child") if width > 420 else ("#composer","#starter","#demo-account-actions a.primary")
                    for sel in check_sels:
                        target=p.locator(sel);expect(target).to_be_visible()
                        if sel != "#demo-account-actions a.primary":
                            assert border_ratio(target)>=3,(width,mode,sel,border_ratio(target))
                    p.locator("#demo-account-actions a").first.click()
                    target=p.locator("#guest-auth-email");expect(target).to_be_visible();assert border_ratio(target)>=3
                    target=p.locator('#info [data-auth-method="google"]');expect(target).to_be_visible()
                    assert border_ratio(target)>=3,(width,mode,"guest Google method tile",border_ratio(target))
                    p.keyboard.press("Escape")
                    p.goto(APP+"#?panel=settings");target=p.locator("#guest-theme");expect(target).to_be_visible();assert border_ratio(target)>=3
                    p.goto(LOGIN);target=p.locator("#auth-email");expect(target).to_be_visible();assert border_ratio(target)>=3
                    target=p.locator("#google-login");expect(target).to_be_visible();assert border_ratio(target)>=3
            if "layout" in groups:
                for mode in ["light","dark","system"]:
                    p.emulate_media(color_scheme="dark" if mode=="system" else "light")
                    for lang in ["en","ta"]:
                        home(mode,lang)
                        if mode=="system":assert p.evaluate("getComputedStyle(document.documentElement).colorScheme")=="light"
                        for a in p.locator("#demo-account-actions a:visible").all():
                            assert a.bounding_box()["height"]>=44
                            assert a.evaluate("e=>parseFloat(getComputedStyle(e).paddingInlineStart)")>=8
                            assert a.bounding_box()["x"]>=0 and a.bounding_box()["x"]+a.bounding_box()["width"]<=width+1
                        if lang=="ta":
                            login=p.locator("#demo-account-actions a.primary span")
                            expect(login).to_have_text("உள்நுழைக")
                            assert login.evaluate("""e=>{const r=document.createRange();r.selectNodeContents(e);return new Set([...r.getClientRects()].map(x=>Math.round(x.y))).size}""")==1
                        h=p.locator("#entry h1");starter=p.locator("#starter")
                        r=h.bounding_box();z=starter.bounding_box()
                        assert abs((r["x"]+r["width"]/2)-(z["x"]+z["width"]/2))<2,(width,lang,r,z)
                        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        if os.getenv("OXYGEN_VISUAL_CAPTURE") and mode in ("light","dark"):
                            p.screenshot(path=str(Path(os.environ["OXYGEN_VISUAL_CAPTURE"])/f"home-{width}-{mode}-{lang}.png"))
            if "layout" in groups and width<=390:
                def safe_font(sel):
                    el=p.locator(sel).first;expect(el).to_be_visible()
                    assert el.evaluate("e=>parseFloat(getComputedStyle(e).fontSize)")>=16,(width,sel,el.evaluate("e=>getComputedStyle(e).fontSize"))
                home()
                safe_font("#prompt")
                p.locator("#demo-account-actions a").first.click();safe_font("#guest-auth-email");p.keyboard.press("Escape")
                p.goto(APP+"#?panel=help");safe_font("#guest-help-search")
                p.goto(APP+"#?panel=plugins");safe_font(".directory-search input")
                p.goto(LOGIN);safe_font("#auth-email")
            assert not denied and not errors,(denied,errors)
            c.close();print(f"PASS {width}x{height} DPR1: {','.join(groups)}",flush=True)
        b.close()
if __name__=="__main__":run(sys.argv[1:] or ["contrast","layout"])
