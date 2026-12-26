"""Actual guest visual route layout and navigation on local static fixtures."""
import os,shutil,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from backend.guest_static import GuestStatic
ROOT=Path(__file__).resolve().parents[1];HOST='https://oxygen.test';APP=HOST+'/oxygen-app/'
SELECTED=os.getenv('OXYGEN_VISUAL_PANEL','help,plans,plugins,images').split(',')
def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        work=Path(tmp)
        for folder in ('guest/public-preview','guest/before-login','guest/oxygen-private-preview/ui','scripts'):
            shutil.copytree(ROOT/folder,work/folder)
        subprocess.run(['node',str(work/'scripts/build_unified_guest.mjs'),str(work)],check=True,env={**os.environ,'OXYGEN_GUEST_SEARCH':'tavily-basic','OXYGEN_GUEST_RESEARCH':'brief','OXYGEN_GUEST_IMAGES':'cloudflare-free','OXYGEN_PUBLIC_GUEST_FILES':'bounded'})
        guest=GuestStatic(work/'public-preview-dist');guest.enable_signup();b=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'))
        for w,h,touch,theme in [(1363,936,False,'light'),(500,744,True,'dark'),(390,844,True,'black'),(320,568,True,'system')]:
            c=b.new_context(viewport={'width':w,'height':h},is_mobile=touch,has_touch=touch,reduced_motion='reduce');denied=[]
            c.add_init_script(f"localStorage.setItem('oxygen-preview-theme','{theme}')")
            def route(r):
                u=urlsplit(r.request.url);key=u.path.removeprefix('/oxygen-app/') or 'index.html'
                if u.netloc=='oxygen.test' and r.request.method=='GET' and u.path.startswith('/oxygen-app/') and key in guest.assets:
                    mime,data=guest.assets[key];return r.fulfill(content_type=mime,body=data)
                if u.netloc=='oxygen.test' and u.path=='/auth/firebase/config':return r.fulfill(json={'enabled':True,'expectedOrigin':HOST,'signupEnabled':True,'googleEnabled':True,'qrEnabled':True})
                denied.append(u.path);return r.abort()
            c.route('**/*',route);p=c.new_page();p.goto(APP)
            for key in SELECTED:
                if p.locator('#sidebar').evaluate('e=>e.inert'):p.locator('#open-sidebar' if touch else '#rail-open').click()
                p.locator(f'#sidebar a[data-panel="{key}"]').click();title=p.locator('#panel-title');expect(title).to_be_visible();expect(title).to_be_focused()
                box=title.bounding_box();assert box['y']<125,(key,w,box)
                assert p.evaluate('()=>document.documentElement.scrollWidth<=innerWidth')
                if key=='help':
                    search=p.locator('#guest-help-search');expect(search).to_be_visible();assert search.bounding_box()['height']>=44
                    cards=p.locator('#guest-help-results .panel-card');assert cards.count()>=8
                    if w==1363:assert abs(cards.nth(0).bounding_box()['y']-cards.nth(1).bounding_box()['y'])<2
                    search.fill('unlikely unmatched');expect(p.locator('#guest-help-results .panel-card:visible')).to_have_count(0);expect(p.locator('[role=status].guest-help-search-status')).to_contain_text('No matching')
                    search.press('Escape');expect(search).to_have_value('');expect(cards.first).to_be_visible();search.fill('Web search');expect(p.locator('#guest-help-results .panel-card:visible')).to_have_count(1);expect(p.locator('#guest-help-results .panel-card:visible')).to_contain_text('Tavily');search.press('Escape')
                if key=='plans':
                    cards=p.locator('.guest-plans-grid .panel-card');expect(cards).to_have_count(2)
                    expect(p.locator('#panel')).to_contain_text('does not sell subscriptions or take payments')
                    expect(cards.first).to_contain_text('Usage limits apply')
                    expect(cards.nth(1).get_by_role('link',name='Log in',exact=True)).to_have_attribute('href','/auth/firebase/login')
                    expect(p.locator('.guest-plans-support').get_by_role('link',name='Help')).to_be_visible()
                    assert p.locator('#panel input,#panel form').count()==0
                    if w==1363:assert abs(cards.first.bounding_box()['y']-cards.nth(1).bounding_box()['y'])<2
                if key=='plugins':
                    expect(p.locator('#panel')).to_contain_text('supported tools')
                    archive=p.get_by_role('link',name='Reference directory archive',exact=True)
                    expect(archive).to_be_visible()
                    assert archive.bounding_box()['height']>=44
                    archive.click()
                    expect(p.locator('.plugin-reference-overview')).to_be_visible()
                    search=p.locator('#reference-plugins-search');expect(search).to_be_visible()
                    r=search.bounding_box();assert r['height']>=44 and (w!=1363 or r['width']>=220),r
                    assert p.locator('#reference-plugins-submit').bounding_box()['width']>=44
                    expect(p.get_by_role('link',name='About reference plugin Google Drive',exact=True).first).to_be_visible()
                    expect(p.locator('#panel')).to_contain_text('Directory listings do not connect your accounts.')
                    expect(p.get_by_role('link',name='ChatTPG tools',exact=True)).to_be_visible()
                    assert p.get_by_role('link',name='ChatTPG tools',exact=True).bounding_box()['height']>=44
                    if os.getenv('OXYGEN_VISUAL_CAPTURE'):p.screenshot(path=str(Path(os.environ['OXYGEN_VISUAL_CAPTURE'])/f'{key}-{w}-{theme}.png'))
                    search.fill('Google Drive');expect(p.get_by_role('link',name='About reference plugin Google Drive',exact=True).first).to_be_visible()
                    expect(p.get_by_role('heading',name='Search results',exact=True)).to_be_visible()
                    search.press('Escape');expect(search).to_have_value('');expect(p.locator('.plugin-reference-overview')).to_be_visible()
                if key=='images':
                    field=p.locator('#image-description');send=p.locator('#image-send');expect(field).to_be_visible();expect(send).to_be_disabled()
                    expect(p.locator('#image-help')).to_contain_text('Cloudflare Workers AI')
                    r=p.locator('.image-composer').bounding_box();assert r['y']<200 and 48<=r['height']<=62,r
                    cards=p.locator('.image-example-card');expect(cards).to_have_count(8);expect(cards.first.locator('svg')).to_be_visible()
                    field.fill('Local draft');cards.first.click();expect(field).not_to_have_value('Local draft');expect(p.locator('.image-example-undo')).to_be_visible()
                    p.locator('.image-example-undo').click();expect(field).to_have_value('Local draft');field.fill('');expect(send).to_be_disabled()
                if os.getenv('OXYGEN_VISUAL_CAPTURE'):
                    p.locator('#stage').evaluate('e=>e.scrollTop=0');p.screenshot(path=str(Path(os.environ['OXYGEN_VISUAL_CAPTURE'])/f'{key}-{w}-{theme}.png'))
                back=p.locator('#panel').get_by_role('link',name='Back to chat',exact=True).first;expect(back).to_be_visible();assert back.bounding_box()['height']>=44;back.press('Enter');expect(p.locator('#prompt')).to_be_focused()
                print(f'PASS {key} {w}×{h} {theme}, heading y{box["y"]:.1f}, real navigation/controls, no horizontal overflow',flush=True)
            assert not denied,denied;c.close()
        b.close()
if __name__=='__main__':run()
