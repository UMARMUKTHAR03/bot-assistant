# Verification

## Backend

On Python 3.12.14, the final command `python -m unittest discover -s tests -v` passed 60 tests in 15.988 seconds. Coverage includes account isolation, session invalidation, secret handling, upload download authorization, temporary turns, profile preferences, history and cancellation, browser policy, file generation, media extraction, scheduler recovery and interrupted voice calls. Individual unit tests use test adapters. All web JavaScript parsed with node --check. Docker Compose configuration validated.

## Browser and model checks

Chromium and Playwright used new QA accounts, real Qwen 3 1.7B inference through Ollama, real document creation and a real Chromium reader. The desktop test checked registration, the tools menu, Work, scheduling, PDF download, temporary mode, a Paris answer, response cancellation, rename and reload, Dot, customization, example.com takeover and return, Space, Plugins, Settings, log out and log in. A scheduled summary reached Completed. A separate Space test created a spreadsheet, saved a JS file, produced a Git diff and executed the JS in a sandboxed frame.

The touch viewport test checked navigation, a byte-for-byte upload and download, plugin navigation, theme persistence, mute, minimize, restore and a switch to desktop for the transcript. A synthesized microphone input went through Whisper, model inference and server speech. End Call stopped playback. Reopening an interrupted exchange retrieved the transcript. Dictation produced text, but misrecognized speech in the synthetic test. The mobile run used browser emulation, not physical hardware.

For a repeat run, start a disposable account instance with `python app.py --accounts --port 3011 --data-dir qa-data`. Set QA_URL to http://127.0.0.1:3011/ and PYTHONPATH to the project root, then run `python scripts/smoke.py` and `python scripts/flows.py`. Use a separate test folder, as the tests create accounts, files and timers. Install Chromium, FFmpeg, Whisper weights and the default model first.

## Visual checks

The comparison script processed 20,120 video frames and identified 315 candidate changes at the configured thresholds. It samples every 200 ms. See artifacts/reference-inventory.json and artifacts/feature-matrix.md. Desktop screenshots were compared side by side with the recording, which exposed an extra panel when leaving Dot and a difference in the composer width. Both were adjusted. Nine home viewports were captured from 375×812 to 1920×1080. Only representative states were manually inspected. No pixel-perfect or exhaustive functional claim is made.

## Data and deployment

SQLite backups were migrated on copies. Original main-database row counts were unchanged, including 8 messages, 2 conversations and 19 call records. Both mock messages survived the separate test migration. Integrity and foreign key checks passed. No uploaded account data was published.

A Docker image was built with a temporary CA mount for this environment. Container startup failed while the rootless Docker storage driver copied the image and exhausted the workspace disk. The final scheduler and file fixes were tested directly in Python. The private preview passed HTTP health, account, Secure cookie and a real temporary chat check. There is no verified production deployment.
