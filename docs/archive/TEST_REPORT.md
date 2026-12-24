# Verification

## Backend

On Python 3.12.14, the final command `python -m unittest discover -s tests -v` passed 62 tests in 19.952 seconds. Coverage includes account isolation, session invalidation, secret handling, upload download authorization, temporary turns, profile preferences, history and cancellation, browser policy, file generation, media extraction, scheduler recovery and interrupted voice calls. Individual unit tests use test adapters. All web JavaScript parsed with node --check. Docker Compose configuration validated.

## Browser and model checks

Chromium and Playwright used new QA accounts, real Qwen 3 1.7B inference through Ollama, real document creation and a real Chromium reader. The desktop test checked registration, the tools menu, Work, scheduling, PDF download, temporary mode, a Paris answer, response cancellation, rename and reload, Dot, customization, example.com takeover and return, Space, Plugins, Settings, log out and log in. A scheduled summary reached Completed. A separate Space test created a spreadsheet, saved a JS file, produced a Git diff and executed the JS in a sandboxed frame.

The touch viewport test checked navigation, a byte-for-byte upload and download, plugin navigation, theme persistence, mute, minimize, restore and a switch to desktop for the transcript. A synthesized microphone input went through Whisper, model inference and server speech. End Call stopped playback. Reopening an interrupted exchange retrieved the transcript. Dictation produced text, but misrecognized speech in the synthetic test. The mobile run used browser emulation, not physical hardware.

For a repeat run, start a disposable account instance with `python app.py --accounts --port 3011 --data-dir qa-data`. Set QA_URL to http://127.0.0.1:3011/ and PYTHONPATH to the project root, then run `python scripts/smoke.py` and `python scripts/flows.py`. Use a separate test folder, as the tests create accounts, files and timers. Install Chromium, FFmpeg, Whisper weights and the default model first.

## Visual checks

The comparison script processed 20,120 video frames and identified 315 candidate changes at the configured thresholds. It samples every 200 ms. See artifacts/reference-inventory.json and artifacts/feature-matrix.md. Desktop screenshots were compared side by side with the recording, which exposed an extra panel when leaving Dot and a difference in the composer width. Both were adjusted. Nine home viewports were captured from 375×812 to 1920×1080. Only representative states were manually inspected. No pixel-perfect or exhaustive functional claim is made.

## Data and deployment

SQLite backups were migrated on copies. Original main-database row counts were unchanged, including 8 messages, 2 conversations and 19 call records. Both mock messages survived the separate test migration. Integrity and foreign key checks passed. No uploaded account data was published.

A Docker image was built with a temporary CA mount for this environment. Container startup failed while the rootless Docker storage driver copied the image and exhausted the workspace disk. The final scheduler and file fixes were tested directly in Python. The private preview passed HTTP health, account, Secure cookie and a real temporary chat check. The separate free Render image was built and deployed successfully.

## Hosted voice release

The [public deployment](https://bot-assistant-umarmukthar03.onrender.com/) runs the application from commit `ed5491f`. Its free Docker image now bundles Whisper Tiny Q5_1. Chromium used a generated English WAV through its microphone input. The recognizer, chat model, speech synthesizer and database ran on Render. An initial check during rollout still reached the old image. The checks below ran after Render reported the new revision live.

| Check | Result |
| --- | --- |
| Registration and microphone readiness | Signed in and received ready=true from /api/mic |
| 320, 375 and 390 px layouts | No horizontal document overflow |
| Mobile waveform → mute → minimize → restore | Returned to the same session |
| Resize to desktop and drag | Card moved from x=1094 to x=333 on a 1366 px viewport |
| Voice turn | “What is the capital of France?” → “The capital of France is Paris.” |
| Speech output | /api/tts returned 200 and the browser fired the playing event |
| End and reopen | Both messages appeared again with timestamps |
| Dictation | Confirmed the same question in the composer without sending it |

Historical screenshots from this report are preserved in the corresponding repository revision. See the [current fixture gallery](../screens/README.md).

The local test also waited for playback to finish and verified the microphone returned to Listening. To repeat with a disposable account on a Linux QA server, run `QA_URL=http://127.0.0.1:3011 python scripts/voice_check.py`. This needs Chromium, FFmpeg, eSpeak NG and the Python dependencies. It creates an account and checks a specific English phrase. Other utterances can be misrecognized and the small model sometimes gives an irrelevant answer. Hardware playback, accents, Tamil accuracy and real iOS or Android devices were not verified.
