"""Exercise actual signed-in message renderer with synthetic returned source metadata. No provider or external browsing."""
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(page, width, height, touch):
    page.wait_for_function("() => (window.account && !document.querySelector('#message').disabled && document.body.classList.contains('is-empty-home'))")
    first = {"role":"assistant", "content":"First local answer.", "sources":[
        {"url":"https://news.example.invalid/report", "title":"Local report", "publisher":"Example News",
         "published":"2026-12-01", "retrieved":"2026-12-03"},
        {"url":"https://news.example.invalid/report", "title":"Duplicate"},
        {"url":"https://docs.example.invalid/notes", "title":"Local notes", "retrieved":"2026-12-03"},
        {"url":"mailto:fixture@example.invalid", "title":"Not a web reference"},
        {"url":"broken address", "title":"Not an address"}]}
    second = {"role":"assistant", "content":"Second local answer.", "sources":[
        {"url":"https://other.example.invalid/guide", "title":"Private second answer source"}]}
    invalid = {"role":"assistant", "content":"No usable sources.", "sources":[{"url":"/relative"}]}
    page.evaluate("records => showHistory(records)",[first,second,invalid])
    source = page.get_by_role("button",name="View sources (2)",exact=True)
    expect(page.get_by_role("button",name="View sources (0)")).to_have_count(0)
    if touch: source.tap()
    else: source.focus(); source.press("Enter")
    dialog = page.get_by_role("dialog",name="Sources for this answer")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("button",name="Close")).to_be_focused()
    expect(dialog.get_by_role("listitem")).to_have_count(2)
    expect(dialog.get_by_role("link",name="Local report")).to_have_attribute("href",first["sources"][0]["url"])
    expect(dialog.get_by_role("link",name="Local report")).to_have_attribute("rel","noopener noreferrer")
    expect(dialog).to_contain_text("Example News · news.example.invalid")
    expect(dialog).to_contain_text("Published Dec 1, 2026")
    expect(dialog).to_contain_text("Checked Dec 3, 2026")
    expect(dialog.get_by_role("link",name="Private second answer source")).to_have_count(0)
    assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth + 1")
    if touch: dialog.get_by_role("button",name="Close").tap()
    else: page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(source).to_be_focused()
    page.get_by_role("button",name="View sources (1)",exact=True).click()
    expect(dialog.get_by_role("link",name="Private second answer source")).to_be_visible()
    expect(dialog.get_by_role("link",name="Local report")).to_have_count(0)
    page.evaluate("window.dispatchEvent(new Event('threadchange'))")
    expect(dialog).to_have_count(0)
    print(f"{width}x{height}: isolated answer sources / dates / safe links / focus / close / thread switch",flush=True)


if __name__ == "__main__":
    entry.exercise = exercise
    entry.run()
