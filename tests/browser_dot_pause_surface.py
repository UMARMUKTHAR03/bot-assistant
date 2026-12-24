"""Visible Dot pause/resume surface on actual desktop and touch Chromium; no providers."""
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry

def exercise(p,w,h,touch):
    p.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    if touch:p.locator('.phone-tabs').get_by_role('button',name='TOD',exact=True).tap()
    else:p.locator('#dot-mode-btn').click()
    expect(p.locator('#dot-intro')).to_be_visible()
    editor=p.locator('#message');editor.fill('Private unsent draft');editor.blur()
    p.locator('#assistant-menu summary').click();p.locator('#pause-action').click()
    expect(p.locator('#assistant-paused-badge')).to_be_visible();expect(p.locator('#paused-composer')).to_be_visible();expect(editor).to_be_hidden()
    expect(editor).to_have_value('Private unsent draft');expect(p.locator('#dot-talk')).to_be_disabled();expect(p.locator('#call-open')).to_be_disabled()
    assert p.evaluate('assistantPaused') is True
    p.locator('#resume-composer').click();expect(p.locator('#paused-composer')).to_be_hidden();expect(editor).to_be_visible();expect(editor).to_have_value('Private unsent draft')
    assert p.evaluate('assistantPaused') is False
    expect(p.locator('#call-open')).to_be_enabled();assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
    print(f'PASS {w}x{h}: visible paused header, explicit resume, retained draft',flush=True)

if __name__=='__main__':entry.exercise=exercise;entry.run()
