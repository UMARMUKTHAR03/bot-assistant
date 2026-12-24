"""Browser tests against a separate QA data directory, with real models and synthesized input."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import os, shutil, uuid, tempfile
from backend.tts_engine import synthesize_speech
import subprocess

shots=Path('artifacts/implementation-screenshots')
shots.mkdir(parents=True, exist_ok=True)
url=os.getenv("QA_URL","http://127.0.0.1:3012/")
errors=[]
with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
    wav = Path(folder) / "spoken.wav"
    raw = synthesize_speech("What is the capital of France?",config={"tts_mode":"local"})[1]
    subprocess.run(["ffmpeg","-loglevel","error","-i","pipe:0","-af","adelay=800:all=1,apad=pad_dur=3","-ar","48000",str(wav)],input=raw,check=True)
    browser=playwright.chromium.launch(executable_path=shutil.which("chromium"),args=["--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream","--use-file-for-fake-audio-capture="+str(wav)])
    p=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,permissions=["microphone"])
    p.on("pageerror",lambda e:errors.append(str(e)))
    p.set_default_timeout(8000)
    def click(css):
        p.locator(css).first.click()
    def shot(name):
        p.wait_for_timeout(350)
        p.screenshot(path=shots/(name+'.png'))
        print(name,errors)
    p.goto(url)
    p.fill("[name=name]","Alex")
    p.fill("[name=email]",uuid.uuid4().hex+"@example.org")
    p.fill("[name=password]",uuid.uuid4().hex)
    click("form button[type=submit]")
    p.wait_for_selector("#message:enabled")
    click("#sidebar-toggle")
    shot("mobile-sidebar")
    click("#sidebar-space-btn")
    shot("mobile-space")
    click("#space-view header button")
    with p.expect_file_chooser() as chooser:
        p.get_by_role("button", name="Upload file",exact=True).click()
    chooser.value.set_files(dict(name="readme.txt",mimeType="text/plain",buffer=b"Mobile file round trip"))
    click(".ws-row")
    p.get_by_text("Mobile file round trip",exact=True).wait_for()
    shot("mobile-file")
    with p.expect_download() as downloaded:
        p.get_by_role("button",name="Download",exact=True).click()
    assert Path(downloaded.value.path()).read_bytes()==b"Mobile file round trip"
    click(".ws-dialog header button")
    click("#space-view [title='Back to chat']")
    click("#sidebar-toggle")
    click("#sidebar-plugins-btn")
    shot("mobile-plugins")
    p.reload()
    click("#sidebar-toggle")
    click(".sidebar-account-row")
    click(".pref-menu button:text-is('Settings')")
    shot("mobile-settings")
    click("[data-settings-cat=appearance]")
    click("button[data-mode=light]")
    p.wait_for_function("() => (document.documentElement.dataset.theme==='light')")
    shot("mobile-appearance")
    p.reload()
    p.wait_for_function("() => (window.prefs?.theme==='light')")
    click("#sidebar-toggle")
    click("#dot-mode-btn")
    click("#call-open")
    shot("mobile-call")
    click("#call-mute")
    p.wait_for_function("() => (activeCall.muted && !activeCall.device)")
    click("#call-minimize")
    shot("mobile-minimized")
    click("#call-restore")
    click("#call-mute")
    p.set_viewport_size({"width":1366,"height":768})
    click("#live-transcript")
    p.wait_for_selector("#call-panel[data-phase=Speaking]",timeout=120000)
    print(p.evaluate("activeCall.lines"))
    shot("transcript")
    click("#call-end")
    assert p.evaluate("!activeCall && !activeSpeechAudio && !speech.speaking")
    p.wait_for_selector(".call-ended")
    click("#transcript-close")
    p.locator(".call-ended").last.click()
    p.wait_for_selector(".transcript-messages li.assistant")
    shot("completed")
    click("#transcript-close")
    click("#mic")
    shot("dictate")
    p.wait_for_timeout(3800)
    click("#dictation-confirm")
    p.wait_for_selector("#dictation-bar", state="hidden", timeout=90000)
    assert p.input_value("#message").strip(), "No final dictation"
    print("dictated",p.input_value('#message'))
    assert not errors,errors
    browser.close()
