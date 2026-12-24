"""Two first-party interactions in an isolated fixture: real scheduler, synthetic frame response."""
from base64 import b64decode
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import os
import secrets
import sqlite3

from playwright.sync_api import expect, sync_playwright
from tests.browser_assistant_controls import Quiet, ready
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs

PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a/3sAAAAASUVORK5CYII=")
POINTS = [{"label": "First control", "x": 25, "y": 20}, {"label": "Second control", "x": 75, "y": 70}]


def exercise(browser, origin, server, phone):
    ctx = browser.new_context(viewport={"width":390 if phone else 1363, "height":844 if phone else 936},
                              has_touch=phone, is_mobile=phone, service_workers="block", reduced_motion="reduce")
    outside, posts, errors = [], [], []
    def route(r):
        if r.request.url == origin + "/api/skydive":
            payload = r.request.post_data_json
            assert r.request.method == "POST" and payload["frame"] and payload["question"] == "Find the two controls"
            posts.append(True)
            return r.fulfill(json={"answer": "The controls are marked.", "points":POINTS})
        if r.request.url.startswith(origin + "/"): return r.continue_()
        outside.append(r.request.url.split(":", 1)[0]); return r.abort()
    ctx.route("**/*", route)
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
        "email":("touch" if phone else "desktop")+"@example.test","name":"Activity QA","password":secrets.token_urlsafe(18)}).ok
    # Seed a real, local confirmation-free reminder (not a researched or external action).
    tasks=lambda:ctx.request.get(origin+"/api/tasks").json()["tasks"]
    create=lambda title:ctx.request.post(origin+"/api/tasks",headers={"Origin":origin},
        data={"action":"add","title":title,"prompt":"Fixture reminder content","kind":"reminder","intervalMinutes":60,"delayMinutes":60})
    assert create("Run history fixture").ok
    t=tasks()[0]
    chat = list(server.accounts.workspaces.values())[-1]
    def run_now():
        with sqlite3.connect(chat.database) as db:
            db.execute("UPDATE scheduled_tasks SET next_run_at='2000-01-01T00:00:00+00:00' WHERE id=?", (t["id"],))
        assert chat.scheduler.run_due_once()==1
    run_now();run_now()
    assert len(tasks()[0]["runs"])==2
    assert create("New task fixture").ok
    page=ctx.new_page();page.set_default_timeout(6500);page.on("pageerror",lambda e:errors.append(str(e)))
    go=lambda el: el.tap() if phone else el.click()
    page.goto(origin,wait_until="domcontentloaded")
    ready(page,"window.account&&!document.querySelector('#message').disabled&&typeof window.openSkydive==='function'")
    if phone:
        nav=page.locator(".phone-tabs")
        go(nav.get_by_role("button",name="More",exact=True))
        go(page.locator(".phone-grid").get_by_role("button",name="Skydive",exact=True))
    else:
        go(page.locator("#attach"))
        go(page.locator("#attachment-menu").get_by_role("button",name="Skydive"))
    sky =page.locator("#skydive")
    go(sky.get_by_role("button",name="Expand Skydive"))
    with page.expect_file_chooser() as chooser: go(sky.get_by_role("button",name="Image or video",exact=True))
    chooser.value.set_files({"name":"fixture.png","mimeType":"image/png","buffer":PNG})
    expect(sky.get_by_alt_text("Selected screenshot")).to_be_visible()
    assert not posts
    field=sky.get_by_label("Ask Skydive")
    field.fill("Find the two controls");go(sky.get_by_role("button",name="Send to Skydive"))
    marker=sky.get_by_role("group",name="Frame markers")
    expect(marker.get_by_role("button")).to_have_count(2)
    expect(sky.locator(".sky-frame .sky-pin")).to_have_count(2)
    first=marker.get_by_role("button",name="Remove marker 1: First control")
    if phone:
        assert first.bounding_box()["height"]>=44;go(first)
    else:
        first.focus();first.press("Enter")
    second=marker.get_by_role("button",name="Remove marker 2: Second control")
    expect(second).to_be_focused();expect(sky.locator(".sky-frame .sky-pin")).to_have_count(1)
    go(sky.get_by_role("button",name="Enlarge"))
    enlarged=page.get_by_role("dialog",name="Inspect frame")
    expect(enlarged.locator(".sky-pin")).to_have_count(1)
    go(enlarged.get_by_role("button",name="Close",exact=True))
    go(second);expect(marker).to_have_count(0);expect(field).to_be_focused()
    expect(sky.locator("canvas")).to_be_visible();expect(sky.locator(".sky-result")).to_have_text("The controls are marked.")
    assert len(posts)==1
    # A cancelled request may reject after Stop; it cannot overwrite the new neutral state.
    page.evaluate("""() => {const original=request;window.fixtureReject=null;
      request=(path, opts)=>path==='/api/skydive'?new Promise((resolve,reject)=>window.fixtureReject=reject):original(path,opts);}""")
    field.fill("Other frame question");go(sky.get_by_role("button",name="Send to Skydive"))
    ready(page,"typeof window.fixtureReject==='function'");go(sky.get_by_role("button",name="Stop",exact=True))
    page.evaluate("() => window.fixtureReject(new Error('stale fixture error'))")
    expect(sky.locator(".sky-result")).to_contain_text("Stopped.");expect(sky.locator("canvas")).to_have_count(0)
    go(sky.get_by_role("button",name="Close Skydive"))
    if phone:go(nav.get_by_role("button",name="Dot",exact=True))
    else:go(page.locator("#dot-mode-btn"))
    act=page.get_by_role("tab",name="Activity",exact=True)
    if not act.is_visible():go(page.locator("#profile-identity"))
    go(act)
    listing=page.get_by_role("region",name="Scheduled tasks",exact=True)
    go(listing.get_by_role("button",name="New task fixture"))
    new=page.get_by_role("dialog",name="New task fixture")
    expect(new).to_contain_text("No runs recorded yet.");go(new.get_by_role("button",name="Close",exact=True))
    go(listing.get_by_role("button",name="Run history fixture"))
    detail=page.get_by_role("dialog",name="Run history fixture")
    timeline=detail.get_by_role("list",name="Recent runs, newest first")
    expect(timeline.get_by_role("listitem")).to_have_count(2)
    saved=next(row for row in tasks() if row["id"]==t["id"])
    assert timeline.locator("time").evaluate_all("(els)=>els.map(el=>el.dateTime)")==[r["time"] for r in saved["runs"]]
    assert timeline.locator("strong").all_text_contents()==["Completed","Completed"]
    expect(timeline.get_by_role("listitem").first).to_contain_text("Fixture reminder content")
    go(detail.get_by_role("button",name="Edit task"))
    edit=page.get_by_role("dialog",name="Edit task");edit.get_by_label("Title",exact=True).fill("Renamed from Activity")
    go(edit.get_by_role("button",name="Save changes"));expect(edit).to_be_hidden()
    go(listing.get_by_role("button",name="Renamed from Activity"))
    detail=page.get_by_role("dialog",name="Renamed from Activity")
    expect(detail.get_by_role("listitem")).to_have_count(2)
    go(detail.get_by_role("button",name="Pause",exact=True));expect(detail).to_be_hidden()
    assert not next(row for row in tasks() if row["id"]==t["id"])["enabled"]
    go(listing.get_by_role("button",name="Renamed from Activity"))
    expect(detail).to_contain_text("Not scheduled");go(detail.get_by_role("button",name="Resume",exact=True))
    expect(detail).to_be_hidden()
    assert next(row for row in tasks() if row["id"]==t["id"])["enabled"]
    assert not outside and not errors and len(posts)==1,(outside,errors)
    ctx.close();print("PASS " + ("390×844 touch" if phone else "1363×936 desktop") + ": source stays local until Send; markers individual removal + inspect/keyboard; stale error after Stop; real activity timeline/edit/pause/resume; no external requests.")


def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start();origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            try:
                for phone in [False,True]: exercise(browser,origin,server,phone)
            finally:browser.close()
        finally:server.shutdown();server.server_close()


if __name__=="__main__":run()
