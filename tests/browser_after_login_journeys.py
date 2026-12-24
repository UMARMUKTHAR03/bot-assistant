"""Signed-in UI journeys at three sizes using disposable accounts, no external providers."""
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def journeys(p, width, height, touch):
    p.set_default_timeout(15000);p.set_default_navigation_timeout(30000)
    expect.set_options(timeout=12000)
    p.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
    def rail():
        if touch and not p.locator('body').evaluate("e=>e.classList.contains('mobile-sidebar-open')"):
            p.locator('#sidebar-toggle').click()
    def side(selector):
        rail(); p.locator(selector).click()
    def row(name):
        return p.locator('.thread-row').filter(has=p.get_by_text(name, exact=True))
    def action(name, kind):
        rail(); target=row(name); expect(target).to_have_count(1)
        target.locator('.thread-select').focus()
        target.locator('.thread-more-btn').click()
        p.locator('#thread-context-menu [data-ctx='+kind+']').click()
    def choose(name):
        rail(); row(name).locator('.thread-select').click()
    def turn(text):
        p.locator('#message').fill(text); p.locator('#send').click()
        expect(p.locator('#messages .assistant').last).to_contain_text(text)
    def archived_toggle():
        side('#recents-organize-btn'); p.locator("#organize-menu [data-organize-group='Filter by']").click();p.locator('#filter-archived-btn').click()
    A='Cobalt fixture'; B='Saffron fixture'; R='Renamed cobalt'
    turn(A); side('#new-chat-btn'); expect(p.locator('#messages .message')).to_have_count(0); turn(B)
    choose(A); expect(p.locator('#messages')).to_contain_text(A); expect(p.locator('#messages')).not_to_contain_text(B)
    action(A,'rename'); field=p.get_by_role('textbox',name='Chat title'); expect(field).to_be_focused(); field.fill('Cancelled rename'); field.press('Escape'); expect(row(A)).to_have_count(1)
    action(A,'rename'); field=p.get_by_role('textbox',name='Chat title'); field.fill(R); field.press('Enter'); expect(row(R)).to_have_count(1)
    action(R,'pin'); expect(row(R).locator('[aria-label=Pinned]')).to_have_count(1)
    action(R,'archive'); expect(row(R)).to_have_count(0); archived_toggle(); expect(row(R)).to_have_count(1)
    action(R,'archive'); archived_toggle(); expect(row(R)).to_have_count(1)
    action(R,'delete'); p.locator('dialog[open]').get_by_role('button',name='Cancel',exact=True).click(); expect(row(R)).to_have_count(1)
    action(R,'delete'); p.locator('dialog[open]').get_by_role('button',name='Delete chat',exact=True).click(); expect(row(R)).to_have_count(0); expect(row(B)).to_have_count(1)
    choose(B); expect(p.locator('#messages')).to_contain_text(B); p.reload(); rail(); expect(row(R)).to_have_count(0); choose(B); expect(p.locator('#messages')).to_contain_text(B)
    rail(); account=p.get_by_role("button",name="Account menu",exact=True)
    account.press("Space")
    expect(account).to_have_attribute("aria-expanded","true")
    expect(p.locator("#account-menu-panel button").first).to_be_focused()
    p.keyboard.press("Escape")
    expect(account).to_have_attribute("aria-expanded","false");expect(account).to_be_focused()
    for opener,view,back in [('#sidebar-space-btn','#space-view','#space-view button[aria-label="Back to chat"]'),('#sidebar-plugins-btn','#plugins-view','#plugins-view-back'),('#settings-open','#full-settings-view','#full-settings-back')]:
        side(opener); expect(p.locator(view)).to_be_visible()
        if view == '#plugins-view':
            expect(p.locator('#plugins-view .reference-catalog-link')).to_have_count(0)
            search=p.locator('#plugins-view input[type=search]'); search.fill('Gmail')
            card=p.locator('#plugins-view .directory-entry').filter(has_text='Gmail')
            expect(card).to_contain_text('Service unavailable · Local only')
            expect(card.locator('img')).to_have_js_property('complete',True)
            assert card.locator('img').evaluate('i=>i.naturalWidth===64')
            expect(card.locator('img')).to_have_attribute('src','/plugin-category/communication.png')
            card.click(); dlg=p.locator('dialog[open]'); expect(dlg).to_contain_text('Local read-only connectors are available in a local installation'); expect(dlg).to_contain_text('Not connected. Service unavailable: hosted authorization for this service has not been configured.')
            expect(dlg.locator('input[type=password]')).to_have_count(0); dlg.get_by_role('button',name='Close',exact=True).click()
            p.locator('#plugins-view select[aria-label="Filter directory"]').select_option('available')
            expect(card).to_have_count(0)
            tabs=p.locator('#plugins-view').get_by_role('tablist')
            plugins=tabs.get_by_role('tab',name='Plugins'); skills=tabs.get_by_role('tab',name='Skills')
            plugins.focus();p.keyboard.press('ArrowRight')
            expect(skills).to_have_attribute('aria-selected','true')
            expect(skills).to_be_focused()
            expect(p.locator('#plugins-view input[type=search]')).to_have_accessible_name('Search skills')
            filter_=p.locator('#plugins-view select[aria-label="Filter directory"]')
            filter_.select_option('installed')
            assert not p.locator('#plugins-directory-grid').get_by_text('Suggested',exact=False).count()
            p.keyboard.press('ArrowLeft')
            expect(plugins).to_have_attribute('aria-selected','true')
            expect(filter_).to_have_value('all')
            assert p.locator(view).evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        if view == '#full-settings-view':
            expect(p.get_by_role('searchbox',name='Search settings')).to_be_visible()
            p.get_by_role('searchbox',name='Search settings').fill('nothing matches xyz')
            expect(p.locator('.settings-search-empty')).to_be_visible()
            p.get_by_role('searchbox',name='Search settings').fill('Account')
            expect(p.locator('.settings-search-empty')).to_be_hidden()
            p.locator('[data-settings-cat=account]').click()
            expect(p.locator('#full-settings-content')).to_contain_text('Name')
            expect(p.locator('[data-settings-cat=account]')).to_have_attribute('aria-current','page')
            p.get_by_role('searchbox',name='Search settings').fill('')
        if p.locator(back).is_visible(): p.locator(back).click()
        else: side('#new-chat-btn')
        expect(p.locator(view)).to_be_hidden()
    side('#dot-mode-btn'); expect(p.locator('#dot-intro')).to_be_visible(); expect(p.locator('#dot-talk')).to_be_visible(); expect(p.locator('#dot-remind')).to_be_visible()
    side('#sky-open'); sky=p.locator('#skydive'); expect(sky).to_be_visible(); sky.get_by_role('button',name='Expand Skydive').click(); expect(sky.get_by_role('textbox',name='Ask Skydive')).to_be_visible(); sky.get_by_role('button',name='Close Skydive').click(); expect(sky).to_be_hidden()
    assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
    print(f'PASS {width}x{height}: isolated chats, rename, pin, archive/restore, delete/cancel/persistence, files/plugins/settings, assistant and screen guide entry')

if __name__=='__main__':
    entry.exercise=journeys
    entry.run()
