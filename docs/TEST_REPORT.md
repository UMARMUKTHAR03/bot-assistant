# Verification · 18 December 2026

Tests ran on Linux with Python 3.12.14 and Chromium. Browser checks used disposable local accounts and generated data. The screenshots in the README are from these runs. No user recording, private transcript, model weights or provider keys are included.

| Check | Result |
| --- | --- |
| Python suite | 88 tests passed. Includes account isolation, history, temporary-chat privacy, Unicode search, locking, feedback, effort routing, files, browser restrictions, voice and scheduling. |
| Personal models | Simulated OpenAI and Gemini responses verified model discovery, key isolation, disconnect, search citations, missing evidence, speech routing and a full browser connection flow. No paid API calls were made. |
| Current information | Live public checks returned Chennai weather, a dated USD/INR reference rate, BBC news and Wikipedia results. Automated fixtures reject stale weather and mismatched currencies. |
| Installed layout | Chromium checked the manifest, icons, service worker control and Dot entry at widths from 320 to 1440 pixels, including landscape and reduced motion. These checks do not install native binaries. |
| JavaScript and Compose | Node syntax checks for all scripts and Docker Compose configuration validation passed. |
| Desktop and phone layout | Chromium captured 1920×1080, 1440×900, 1366×768, 1280×720, 1024×768, 768×1024, 430×932, 390×844 and 375×812. No horizontal page overflow on the home screen. |
| Other browser engines | Firefox 162 and WebKit 27.2 on Linux passed signup, the login toggle, Dot, opening the API panel, sending a calculation, resizing and returning to a new chat. WebKit used an iPhone viewport and user agent. |
| Chat and work | Registration, sign-in after logout, streaming, stopping a reply, PDF creation and download, rename persistence, task creation, classic tabs, the profile, browser controls and settings passed. |
| Navigation | Long press, pin persistence, tool search, profile, response effort, saving a temporary conversation, vote changes, message-body search, keyboard shortcuts, desktop shortcuts and the usage view passed. |
| Files | A text upload opened in Space and downloaded byte-for-byte unchanged. |
| Skydive | Verified local navigation, image recognition, pin rendering, zoom, double Escape and synthetic camera release on stop, minimize and hang-up. Mock provider events covered OpenAI frame input, Gemini visual voice responses, image metadata removal and frame exclusion from SQLite. |
| Dot | Reviewed and dismissed a proposed reminder, created a daily task, then checked recurrence in a downloaded calendar event. Downloaded a UTF-8 email draft, decoded its subject and checked its body. |
| Desktop helper | Synthetic screenshots exercised Tesseract label recognition, scaling, invalid coordinates and stale-region rejection. No real desktop input was sent. |
| Voice | Browser tests exercised real Whisper Tiny, SmolLM2 135M and eSpeak NG. A generated WAV supplied microphone input. Caption toggle, mute, restore, drag, listening, interruption by speaking, output playback, live and saved transcripts, text download, dictation and releasing the microphone on thread change passed. |
| Render runtime | The [production-image job](https://github.com/UMARMUKTHAR03/bot-assistant/actions/workflows/verify.yml) builds and starts the Render image for each push. The local Render launcher also passed health and voice checks. The local Docker driver ran out of disk space while copying layers. |

## Continuous verification

[GitHub Actions](https://github.com/UMARMUKTHAR03/bot-assistant/actions/workflows/verify.yml) runs the Python, JS and Compose checks and a separate production-image job. The latter builds the unmodified `Dockerfile.render`, starts it on loopback with disposable storage, then runs navigation, Skydive, Dot and voice checks against that container. It does not connect to a production account or deploy the site. See each run for the results at that commit.

## Reproduce locally

Install Python dependencies, Node.js, FFmpeg, Tesseract, Chromium and the system packages in the Dockerfile. If Chromium is unavailable on PATH, use `python -m playwright install chromium`. See [the README](../README.md) for model setup.

```sh
python -m unittest discover -s tests -v
for script in web/js/*.js; do node --check "$script" || exit 1; done
docker compose config -q
```

Start a separate server with a working model, transcription and speech output. The browser checks register accounts, write files and schedule jobs. Keep this test data separate from real workspaces.

```sh
python app.py --accounts --port 3012 --data-dir qa-data
```

Run the following commands from the repository root in another shell with the same Python environment.

```sh
export QA_URL=http://127.0.0.1:3012/
python -m scripts.smoke
python -m scripts.navigation
python -m scripts.flows
python -m scripts.skydive_check
python -m scripts.voice_check
```

The smoke check also needs a functioning sandboxed Chromium install on the server. The free image omits this browser. Screenshots are written under `artifacts/implementation-screenshots/`, which Git ignores.

## Speech and live sources

A synthetic English microphone initially misheard weather questions about Paris and London. A short generic vocabulary hint improved those two questions on the tiny decoder with English selected. The end-to-end check then recognized the cities, fetched Open-Meteo, played synthesized answers and showed the linked source in each transcript. New York City also returned a sourced answer. The mobile transcript download was checked for a working source URL. The hint uses no chat content. Automatic language detection and other languages stay independent of the English hint.

Recognition remains sensitive to pronunciation. In a separate offline speech comparison, the tiny model confused a city name and repeated a short question. The larger quantized model took more memory and repeated text with the same short audio context. The free server keeps the smaller model. For important details, review dictation before sending.

## Remaining validation

The tests used browser emulation and a synthetic microphone. They cannot measure real phone acoustics, Safari audio permissions, Bluetooth routing or echo cancellation on physical devices. Recognition varied with the audio sample. A longer sample was once transcribed incorrectly. The final single-question check transcribed “What is the capital of France?” and the model replied “The capital of France is Paris.” Tests did not exercise commercial APIs, private connectors, Windows startup, production accounts or sustained load. See [known limitations](KNOWN_LIMITATIONS.md).
