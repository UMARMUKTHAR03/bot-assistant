"""Exercise the hosted speech pipeline against a disposable QA account."""
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def check(browser, url):
    errors = []
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True,
                            has_touch=True, permissions=["microphone"])
    page.set_default_timeout(90000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    page.fill("[name=name]", "QA")
    page.fill("[name=email]", secrets.token_hex(12) + "@example.invalid")
    page.fill("[name=password]", secrets.token_urlsafe())
    page.click("form button[type=submit]")
    page.wait_for_selector("#message:enabled")
    page.wait_for_selector("#mic:enabled")
    page.evaluate("window.prefs.speechLanguage = 'en-US'")
    page.locator("#voice-shortcut").wait_for(state="visible")
    page.tap("#voice-shortcut")
    page.wait_for_selector("#call-panel[data-phase=Listening]")
    assert page.evaluate("activeThreadId === activeCall.threadId && activeThreadId !== 'dot'")
    assert page.locator("#thread-header-title").text_content() == "Voice chat"
    page.tap("#call-mute")
    assert page.evaluate("activeCall.muted && !activeCall.device")
    # Standard Voice is not Dot: captions are visible directly on this surface.
    assert page.locator("#call-panel").get_attribute("data-mode") == "voice"
    assert page.locator("#call-options-toggle").is_hidden()
    assert page.locator("#call-cc").is_visible()
    page.tap("#call-cc")
    assert page.get_attribute("#call-cc","aria-pressed") == "false"
    page.tap("#call-cc")
    assert page.get_attribute("#call-cc","aria-pressed") == "true"
    page.tap("#call-minimize")
    page.tap("#call-restore")
    page.tap("#call-mute")
    page.wait_for_selector("#call-panel[data-phase=Speaking]", timeout=150000)
    assert page.evaluate("activeSpeechAudio && !activeSpeechAudio.paused")
    page.wait_for_selector("#call-panel[data-phase=Listening]")
    page.tap("#call-mute")
    page.tap("#live-transcript")
    page.wait_for_selector("#transcript-messages li.assistant")
    bar = page.locator("#call-bar").bounding_box()
    download = page.locator("#transcript-download").bounding_box()
    assert bar["y"] + bar["height"] <= download["y"], "Minimized call covers transcript controls"
    page.tap("#transcript-close")
    page.tap("#call-restore")
    page.set_viewport_size({"width": 1366, "height": 768})
    grip = page.locator("#call-panel .call-identity")
    grip.wait_for()
    rect = grip.bounding_box()
    page.mouse.move(rect["x"] + 60, rect["y"] + 12)
    page.mouse.down()
    page.mouse.move(405, 195, steps=8)
    page.mouse.up()
    assert page.locator("#call-panel").bounding_box()["x"] < 450
    page.click("#live-transcript")
    page.wait_for_selector(".transcript-messages li.assistant")
    page.click("#call-end")
    assert page.evaluate("!activeCall && !activeSpeechAudio && !speech?.speaking")
    page.click("#transcript-close")
    page.locator(".call-ended").last.click()
    page.wait_for_selector(".transcript-messages li.assistant")
    transcript = page.locator(".transcript-messages").inner_text()
    print(transcript)
    assert "france" in transcript.lower() and "paris" in transcript.lower()
    with page.expect_download() as saved:
        page.click("#transcript-download")
    contents = Path(saved.value.path()).read_text().lower()
    assert "france" in contents and "paris" in contents
    page.click("#transcript-close")
    page.click("#mic")
    page.wait_for_selector("#dictation-confirm:enabled")
    page.wait_for_timeout(3800)
    page.click("#dictation-confirm")
    page.wait_for_selector("#dictation-bar", state="hidden")
    text = page.input_value("#message")
    print("Confirmed draft", text)
    assert "france" in text.lower(), text
    # Play the same microphone sample over the reply to test automatic interruption.
    page.click("#new-chat-btn")
    page.evaluate("Object.assign(window.prefs, {handsFree:true,turnPause:'Short'})")
    page.click("#voice-shortcut")
    page.wait_for_selector("#call-panel[data-phase=Listening]")
    assert page.locator("#thread-header-title").text_content() == "Voice chat"
    page.click("#live-transcript")
    page.wait_for_selector("#transcript-messages li.profile-meta")
    assert page.locator("#transcript-download").is_hidden()
    page.click("#transcript-close")
    page.wait_for_selector("#call-panel[data-phase=Speaking]", timeout=60000)
    assert page.evaluate("!!activeCall?.monitor")
    page.wait_for_selector("#call-panel[data-phase=Listening]", timeout=5000)
    assert page.evaluate("activeCall.recording.heardSpeech"), "Playback ended without interruption"
    assert page.evaluate("!activeCall.monitor && !activeCall.work && !activeSpeechAudio")
    page.click("#call-mute")
    assert page.evaluate("!activeCall.monitor && !activeCall.device")
    page.click("#new-chat-btn")
    page.wait_for_selector("#call-panel", state="hidden")
    assert page.evaluate("!activeCall && !handleCallText")
    print("Voice interruption and microphone cleanup passed")
    assert not errors, errors


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        sample = Path(folder) / "question.wav"
        raw = subprocess.run([sys.executable, "backend/espeak_worker.py", "en"],
                             input=b"What is the capital of France?", capture_output=True, check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-af",
                        "adelay=800,apad=pad_dur=2", "-ar", "16000", str(sample)],
                       input=raw.stdout, check=True)
        executable = None if Path(pw.chromium.executable_path).is_file() else shutil.which("chromium")
        browser = pw.chromium.launch(executable_path=executable, args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            "--use-file-for-fake-audio-capture=" + str(sample),
        ])
        check(browser, os.getenv("QA_URL", "http://127.0.0.1:3012/"))
        browser.close()
