"""Actual signed-in one-shot Plan first control in desktop/touch browser fixtures."""
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry

def exercise(p,w,h,touch):
    p.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    ed=p.locator('#message');chip=p.locator('#plan-chip');posts=[]
    p.on('request',lambda r:posts.append(r.post_data_json) if r.url.endswith('/api/chat') else None)
    def toggle():
        p.locator('#attach').click()
        p.locator('#more-composer-tools').click()
        p.locator('#attachment-menu').get_by_role('button',name='Plan first',exact=False).click()
    ed.fill('Create a PDF study plan');toggle();expect(chip).to_be_visible();expect(ed).to_have_value('Create a PDF study plan');assert not posts
    chip.click();expect(chip).to_be_hidden();expect(ed).to_have_value('Create a PDF study plan')
    toggle();p.locator('#send').click()
    expect(p.locator('#messages .message.assistant').last).to_contain_text('Plan only')
    p.wait_for_function('() => !activeSendingTurn()')
    assert posts[-1]['planOnly'] is True;expect(chip).to_be_hidden()
    ed.fill('Ordinary follow up');p.locator('#send').click()
    p.wait_for_function('() => !activeSendingTurn()')
    assert posts[-1]['planOnly'] is False
    # No persistent Plan selection after navigating. Study excludes Plan while active.
    toggle();expect(chip).to_be_visible()
    if touch:p.locator('#sidebar-toggle').click()
    p.locator('#new-chat-btn').click();expect(chip).to_be_hidden()
    p.locator('#attach').click();p.locator('#more-composer-tools').click();p.locator('#attachment-menu').get_by_role('button',name='Study and learn',exact=False).click()
    p.locator('#attach').click();p.locator('#more-composer-tools').click();expect(p.locator('#attachment-menu').get_by_role('button',name='Plan first',exact=False,include_hidden=True)).to_be_hidden()
    p.keyboard.press('Escape')
    print(f'PASS {w}x{h}: select, cancel, one-shot real plan request, normal follow-up, no stale mode',flush=True)

if __name__=='__main__':entry.exercise=exercise;entry.run()
