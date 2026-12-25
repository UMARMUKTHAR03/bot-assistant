"""Guest-only visual research card, pointer/keyboard/touch without provider requests."""
import mimetypes,os,shutil,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
APP='https://oxygen.test/index.html'
def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        work=Path(tmp)
        for folder in ('guest/public-preview','guest/before-login','guest/oxygen-private-preview/ui','scripts'):
            shutil.copytree(ROOT/folder,work/folder)
        subprocess.run(['node',str(work/'scripts/build_unified_guest.mjs'),str(work)],check=True)
        dist=work/'public-preview-dist/oxygen-app';b=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'))
        for w,h,touch in [(1363,936,False),(390,844,True),(320,568,True)]:
            c=b.new_context(viewport={'width':w,'height':h},has_touch=touch,is_mobile=touch,reduced_motion='reduce');denied=[]
            def route(r):
                u=urlsplit(r.request.url);f=(dist/u.path.lstrip('/')).resolve()
                if u.netloc=='oxygen.test' and r.request.method=='GET' and f.is_relative_to(dist) and f.is_file():return r.fulfill(path=str(f),content_type=mimetypes.guess_type(f)[0] or 'application/octet-stream')
                denied.append(u.path);return r.abort()
            c.route('**/*',route);p=c.new_page();p.goto(APP)
            pop=p.locator('#sidebar-research-popover');p.locator('#open-sidebar' if touch else '#rail-open').click();trigger=p.locator('#sidebar button[data-sidebar-research]');expect(trigger).to_be_visible()
            if not touch:
                original=p.evaluate('()=>document.activeElement.id');trigger.hover();expect(pop).to_be_visible();assert p.evaluate('()=>document.activeElement.id')==original
                p.mouse.move(*(lambda r:(r['x']+20,r['y']+20))(pop.bounding_box()));p.wait_for_timeout(350);expect(pop).to_be_visible()
                p.mouse.move(w-20,40);expect(pop).to_be_hidden();trigger.hover();expect(pop).to_be_visible();trigger.click();expect(pop).to_be_visible();p.mouse.move(w-20,40);p.wait_for_timeout(350);expect(pop).to_be_visible()
                p.keyboard.press('Escape');expect(pop).to_be_hidden();expect(trigger).to_be_focused()
                trigger.press('Enter');expect(pop).to_be_visible();trigger.press('Tab');expect(pop.locator('a:visible').first).to_be_focused()
            else:
                trigger.tap();expect(pop).to_be_visible();expect(pop.locator('a:visible').first).to_be_focused()
            expect(pop.locator('.research-popover-art svg')).to_be_visible();expect(trigger).to_have_attribute('aria-expanded','true')
            r=pop.bounding_box();assert r['x']>=0 and r['y']>=0 and r['x']+r['width']<=w+1 and r['y']+r['height']<=h+1,r
            for item in pop.locator('.research-popover-actions a:visible').all():assert item.bounding_box()['height']>=44
            if os.getenv('OXYGEN_VISUAL_CAPTURE'):p.screenshot(path=str(Path(os.environ['OXYGEN_VISUAL_CAPTURE'])/f'research-{w}.png'))
            p.keyboard.press('Escape');expect(pop).to_be_hidden();expect(trigger).to_have_attribute('aria-expanded','false');expect(trigger).to_be_focused()
            assert not denied,denied;c.close();print(f'PASS {w}×{h}: original graphic, bounded card {r}, hover and explicit pointer/keyboard/touch, no provider requests',flush=True)
        b.close()
if __name__=='__main__':run()
