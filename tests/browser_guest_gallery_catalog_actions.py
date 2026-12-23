"""Offline gallery/publisher catalog UI regression; never sends provider traffic."""
import os, shutil, subprocess, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.guest_static import GuestStatic

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        tmp=Path(tmp)
        for src in ('guest/public-preview','guest/before-login','guest/oxygen-private-preview/ui','scripts'):
            shutil.copytree(ROOT/src,tmp/src)
        subprocess.run(['node',str(tmp/'scripts/build_unified_guest.mjs'),str(tmp)],check=True,
                       env={**os.environ,'OXYGEN_GUEST_IMAGES':'','OXYGEN_PUBLIC_GUEST_FILES':'bounded'})
        guest=GuestStatic(tmp/'public-preview-dist')
        b=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'))
        for w,h in ((320,640),(390,844),(1366,850)):
            ctx=b.new_context(viewport={'width':w,'height':h},is_mobile=w<700,has_touch=w<700,service_workers='block',reduced_motion='reduce')
            unexpected=[]; errors=[]
            def serve(route):
                u=urlsplit(route.request.url)
                if u.netloc=='oxygen.test' and not u.query and route.request.method=='GET' and u.path.startswith('/oxygen-app/'):
                    key=u.path.removeprefix('/oxygen-app/') or 'index.html'
                    if key in guest.assets:
                        mime,body=guest.assets[key]
                        return route.fulfill(body=body,content_type=mime)
                unexpected.append((route.request.method,u.netloc,u.path));route.abort()
            ctx.route('**/*',serve);p=ctx.new_page();p.set_default_timeout(8000)
            p.on('pageerror',lambda err:errors.append(str(err)))
            app='https://oxygen.test/oxygen-app/'
            p.goto(app)
            voice=p.locator('#voice'); note=p.locator('#guest-voice-note')
            expect(voice).to_be_disabled();expect(voice).to_have_attribute('aria-describedby','guest-voice-note')
            expect(note).to_contain_text('Voice calls are unavailable here')
            expect(note).to_be_visible()
            prompt=p.locator('#prompt'); prompt.fill('Keep local draft')
            more=p.locator('#more'); more.focus(); more.press('ArrowDown')
            expect(more).to_have_attribute('aria-expanded','true')
            p.keyboard.press('End'); p.keyboard.press('Home');p.keyboard.press('Escape')
            expect(more).to_be_focused();expect(more).to_have_attribute('aria-expanded','false')
            expect(prompt).to_have_value('Keep local draft')
            p.goto(app+'#?panel=images')
            field=p.locator('#image-description'); undo=p.locator('.image-example-undo')
            field.fill('My unsent draft'); cards=p.locator('.image-example-card')
            expect(cards).to_have_count(8)
            for card in cards.all():
                prompt=card.locator('.image-example-copy span').inner_text()
                card.focus();card.press('Enter')
                expect(field).to_have_value(prompt);expect(field).to_be_focused();expect(undo).to_be_visible()
                undo.click();expect(field).to_have_value('My unsent draft');expect(undo).to_be_hidden()
            cards.last.click();field.fill('Manual edit');expect(undo).to_be_hidden()
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            for category,ident in [('all','guest-plugin-search'),('ref:all','reference-plugins-search')]:
                p.goto(app+'#?panel=plugins&category='+category);search=p.locator('#'+ident)
                if w<700:expect(search).to_have_css('font-size','16px')
                search.fill('Trello');search.press('Escape');expect(search).to_be_focused();expect(search).to_have_value('')
                if category=='ref:all':
                    search.fill('Trello');card=p.locator('#reference-results .directory-card').filter(has_text='Trello').first
                    expect(p.locator('#reference-results h2').first).to_have_text('Search results')
                    card.click();expect(p.locator('#panel')).to_contain_text('Connection unavailable in Oxygen.')
                    expect(p.locator('#plugin-detail-connect')).to_have_count(0)
                    p.locator('.plugin-detail-back').click();expect(p.locator('#reference-plugins-search')).to_have_value('Trello')
            assert not errors and not unexpected,(errors,unexpected)
            ctx.close();print('PASS',w,h,'gallery and catalog actions; no off-site/API traffic')
        b.close()
if __name__=='__main__':run()
