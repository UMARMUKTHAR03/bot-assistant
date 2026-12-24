"""Check the exact built directory on desktop/touch, with all network intercepted."""
import os
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.guest_static import GuestStatic
from tests.test_plugin_logo_batch import APPROVED, registry
HOST='https://oxygen.test'
APP=HOST+'/oxygen-app/'
def run():
    expect.set_options(timeout=15000)
    with TemporaryDirectory() as t, sync_playwright() as pw:
        tmp=Path(t)
        for folder in ('guest/public-preview','guest/before-login','guest/oxygen-private-preview/ui','scripts'):
            shutil.copytree(ROOT/folder,tmp/folder)
        subprocess.run(['node',str(tmp/'scripts/build_unified_guest.mjs'),str(tmp)],check=True,env={**os.environ,'OXYGEN_PUBLIC_GUEST_FILES':'bounded'})
        guest=GuestStatic(tmp/'public-preview-dist')
        assert 0<len(guest.assets)<=100 and not any('holds' in k for k in guest.assets)
        browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'))
        meta={r['id']:r for r in registry()}
        for touch in (False,True):
            ctx=browser.new_context(viewport={'width':390 if touch else 1366,'height':844 if touch else 850}, is_mobile=touch,has_touch=touch,service_workers='block',reduced_motion='reduce')
            traffic=[]; errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc=='oxygen.test' and r.request.method=='GET' and u.path.startswith('/oxygen-app/') and not u.query:
                    key=u.path.removeprefix('/oxygen-app/') or 'index.html'
                    if key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body)
                traffic.append((r.request.method,r.request.url));r.abort()
            ctx.route('**/*',route)
            p=ctx.new_page(); p.set_default_timeout(5000); p.set_default_navigation_timeout(30000);p.on('pageerror',lambda e:errors.append(str(e)))
            for id,(name,site) in APPROVED.items():
                p.goto(APP+'#?'+urlencode({'panel':'plugins','category':'ref:all','q':name}))
                card=p.locator(f'a.directory-card[data-tool="{id}"]'); expect(card).to_be_visible()
                entry=card.locator('..')
                expect(entry).to_contain_text('Not a ChatTPG integration')
                expect(entry.locator('.reference-entry-connect')).to_have_count(0)
                link=entry.locator('a.publisher-website')
                expect(link).to_have_attribute('href',site)
                expect(link).to_have_attribute('rel','noopener noreferrer')
                expect(link).to_have_attribute('referrerpolicy','no-referrer')
                expect(link.locator('[data-logo-status]')).to_have_attribute('data-logo-status','verified')
                expect(link.locator('img')).to_have_js_property('complete',True)
                assert link.locator('img').evaluate('i=>i.naturalWidth>0')
                if name=='Framer':
                    assert link.locator('.provider-mark').evaluate("i=>getComputedStyle(i).backgroundColor")=='rgb(23, 23, 23)'
                expect(p.locator('#panel')).to_contain_text(meta[id]['attribution'])
                card.focus(); card.press('Enter')
                expect(p.locator('#panel-title')).to_be_focused()
                expect(p.locator('#panel')).to_contain_text('Independent directory listing.')
                expect(p.locator('#panel .publisher-website')).to_have_attribute('href',site)
                expect(p.locator('#plugin-detail-login,#plugin-detail-connect')).to_have_count(0)
                expect(p.locator('#panel .provider-mark')).to_have_attribute('data-logo-status','verified')
                assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
                p.locator('.plugin-detail-back').click()
                expect(card).to_be_focused()
            p.goto(APP+'#?panel=plugins&category=ref:all&q=Adobe')
            held=p.locator('.directory-card').filter(has_text='Adobe').first
            expect(held.locator('[data-logo-status]')).to_have_attribute('data-logo-status','placeholder')
            expect(held.locator('..')).to_contain_text('Not a ChatTPG integration')
            expect(held.locator('..')).to_contain_text('Service unavailable')
            expect(held.locator('img')).to_have_attribute('src',__import__('re').compile(r'^\./assets/plugin-category-icons/[a-z-]+\.png$'))
            expect(held.locator('img')).to_have_js_property('complete',True)
            assert held.locator('img').evaluate('i=>i.naturalWidth===64')
            expect(held.locator('..').locator('.reference-entry-connect,.publisher-website')).to_have_count(0)
            held.click()
            expect(p.locator('#panel')).to_contain_text('Independent directory listing')
            expect(p.locator('#panel')).to_contain_text('Connection unavailable in ChatTPG.')
            expect(p.locator('#panel')).to_contain_text('ChatTPG category illustration.')
            expect(p.locator('#panel a[href*="/auth/"],#panel .publisher-website')).to_have_count(0)
            for name, exact_id, category in [
                ('Adobe','plugin_asdk_app_69312da8e4dc81919370cb86fd172b6c','creativity'),
                ('Calendly','plugin_asdk_app_69d7f67021c88191bb8aac736eff6cb3','productivity'),
                ('SharePoint','plugin_connector_1p_dca009ae2c848191ae14df3a47c5e7fd','productivity'),
                ('Box','plugin_asdk_app_695bfc98071c8191bac7bc479aa27de7','productivity'),
                ('Teams','plugin_connector_1p_eba8b52fe53881918408d4b46b957644','communication'),
                ('Zoom','plugin_asdk_app_69373a13116c819189d046aea1278836','communication'),
                ('Dropbox','plugin_asdk_app_69b31dc2110c8191b8b47dc98fe5a052','productivity'),
                ('Slack','plugin_asdk_app_69a1d78e929881919bba0dbda1f6436d','communication'),
                ('Canva','plugin_connector_68df33b1a2d081918778431a9cfca8ba','creativity'),
                ('Redfin','plugin_asdk_app_69446e62b0448191925a9c3398500f72','real-estate'),
                ('Outlook Email','plugin_connector_1p_6bcb5879c73c819196abc70016166099','communication'),
                ('Notion','plugin_asdk_app_69c18c28f1188191bf5b8445c4ab0a2e','productivity'),
            ]:
                p.goto(APP+'#?'+urlencode({'panel':'plugins','category':'ref:all','q':name}))
                img=p.locator(f'a.directory-card[data-tool="{exact_id}"] img')
                expect(img).to_have_attribute('src',f'./assets/plugin-category-icons/{category}.png')
                expect(img).to_have_js_property('complete',True)
                assert img.evaluate('i=>i.naturalWidth===64')
            p.goto(APP+'#?'+urlencode({'panel':'plugins','category':'ref:all','q':'Google Drive'}))
            mark=p.locator('a.directory-card[data-tool="plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7"] .provider-mark')
            expect(mark).to_have_attribute('data-logo-status','existing')
            expect(mark.locator('img')).to_have_attribute('src','./assets/google-drive.png')
            assert mark.locator('img').evaluate('i=>i.naturalWidth>0')
            assert not traffic and not errors,(traffic,errors)
            print(f"PASS {'phone' if touch else 'desktop'}: 6 exact local publisher marks, official direct links, disclaimer, back/focus, held placeholders, 12 exact category illustrations, existing Drive mark, no external requests")
            ctx.close()
        browser.close()
if __name__=='__main__':run()
