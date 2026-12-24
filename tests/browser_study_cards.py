"""Real signed-in flashcard editor/review with private Space persistence; no AI calls."""
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry

def exercise(p,w,h,touch):
    p.wait_for_function("() => (window.account && typeof window.openStudyCards==='function' && !document.querySelector('#message').disabled)")
    def open_deck():
        p.locator("#attach").click()
        p.locator('#more-composer-tools').click()
        p.locator("#attachment-menu").get_by_role("button",name="Flashcards",exact=False).click()
        d=p.get_by_role("dialog",name="ChatTPG flashcards")
        expect(d).to_be_visible()
        return d
    d=open_deck()
    d.get_by_label("Deck title").fill("Fixture cards")
    d.get_by_label("Question 1").fill("What is 2+2?")
    d.get_by_label("Answer 1").fill("4")
    d.get_by_role("button",name="Add card",exact=True).click()
    d.get_by_label("Question 2").fill("Capital of UAE?")
    d.get_by_label("Answer 2").fill("Abu Dhabi")
    d.get_by_role("button",name="Review cards").click()
    expect(d.locator(".study-card-face")).to_have_text("What is 2+2?")
    d.get_by_role("button",name="Reveal answer").click()
    expect(d.locator(".study-card-face")).to_have_text("4")
    d.get_by_role("button",name="Again",exact=True).click()
    expect(d.locator(".study-card-face")).to_have_text("Capital of UAE?")
    d.get_by_role("button",name="Reveal answer").click()
    d.get_by_role("button",name="Got it").click()
    expect(d.locator(".study-card-face")).to_have_text("What is 2+2?")
    d.get_by_role("button",name="Reveal answer").click()
    d.get_by_role("button",name="Got it").click()
    expect(d.get_by_text("Review complete",exact=True)).to_be_visible()
    d.get_by_role("button",name="Save deck copy").click()
    expect(d.get_by_role("status")).to_contain_text("Saved to Space")
    d.get_by_role("button",name="Close",exact=True).click()
    p.reload();p.wait_for_function("() => (window.account && typeof window.openStudyCards==='function' && !document.querySelector('#message').disabled)")
    d=open_deck();d.get_by_role("button",name="Open saved deck").click()
    d.get_by_role("button",name=r"Fixture-cards-",exact=False).click()
    expect(d.get_by_label("Deck title")).to_have_value("Fixture cards")
    expect(d.get_by_label("Answer 2")).to_have_value("Abu Dhabi")
    d.get_by_label("Answer 2").fill("Abu Dhabi, UAE")
    d.get_by_role("button",name="Save deck copy").click()
    expect(d.get_by_role("status")).to_contain_text("Saved to Space")
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(f"PASS {w}x{h}: create, flip, missed card revisit, save, reopen and edit copy",flush=True)
    d.get_by_role("button",name="Close",exact=True).click()

if __name__=="__main__":
    entry.exercise=exercise
    entry.run()
