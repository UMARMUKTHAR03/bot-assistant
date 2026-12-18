# Oxygen · Bot Assistant

[**Open Oxygen ↗**](https://bot-assistant-umarmukthar03.onrender.com/) · [Setup](#run-locally) · [Skydive](docs/SKYDIVE.md) · [Voice](#talk-to-dot) · [Deployment](docs/DEPLOYMENT.md) · [Test report](docs/TEST_REPORT.md)

Oxygen is an installable web app for conversations, voice calls, research and files. Ask Dot a question, follow its sources, or keep a conversation with the documents in your project. Use the host model or connect your own OpenAI or Gemini key.

[![Verify assistant](https://github.com/UMARMUKTHAR03/bot-assistant/actions/workflows/verify.yml/badge.svg?branch=main)](https://github.com/UMARMUKTHAR03/bot-assistant/actions/workflows/verify.yml) · [Model & API](#connect-your-model) · [Install on phone or desktop](docs/PLATFORMS.md)

> [!IMPORTANT]
> The free Render demo can take time to wake up. Its temporary disk can lose accounts, chats, transcripts and files on a restart or deployment. Use a unique password and avoid sensitive material. For durable data, use a persistent volume and [backups](docs/DEPLOYMENT.md).

![Desktop home with history, suggestions and a single composer](docs/screens/desktop.webp)

## Skydive and Dot

Open **Skydive** beside your profile, in the composer **+** menu or in **More** on a phone. Press **Ctrl + Space** to open it from the keyboard. Try “Find voice settings”, then choose **Do it**. Share a screenshot, camera, screen or paused video frame to locate a visible label. Connect a vision model for scene analysis.

![Skydive locating an email field on a sample screenshot](docs/screens/skydive.webp)

- **Dot tasks** turn “Remind me to stretch in 15 minutes every day” into a [schedule you can review](docs/screens/review-task.webp). Schedule summaries and public research, check activity or export a calendar event.
- **Email** accepts an uploaded `.eml` message for analysis. Choose **Draft email** under a reply to edit it and download a draft. You choose when to send from your email client.
- **Desktop helper** can find a visible label locally and click it once after confirmation. It runs separately from the website.

Read the [guide to setup, screen capture and data sharing](docs/SKYDIVE.md).

## Connect your model

1. Sign in to Oxygen with an Oxygen account. Open **Settings → General → Model & API**. You can also use **More → Model & API** on a phone or the model menu in the composer.
2. Select **OpenAI** or **Google Gemini**. Paste a restricted API key in the password field and choose **Get models**. Choose a model returned for the key. Availability depends on the provider and project.
3. Choose **Auto** for detected current questions, **Always** for web research on each model reply, or **Off**. OpenAI users can opt into paid transcription and an AI-generated voice. Select **Connect**. Check the model name in the composer before sending.
4. **Disconnect** restores the host model. The server holds a connected key in memory for this login for up to six hours after connecting or updating it. Logout and server restarts remove it. Use a trusted host, set provider limits and keep keys out of messages and Git.

Model calls can send conversation context, selected memory, instructions and attachments to the provider. Charges for API models, web tools and speech are separate from consumer subscriptions. See [provider data handling](docs/INFERENCE.md).

### Check current information

Ask “What’s the weather in Chennai?” or “Convert 100 USD to INR”. Without a personal key, enable **Online research** first. The built-in tools can retrieve weather estimates, dated exchange rates, BBC headlines, Wikipedia summaries and scholarly results. For broader coverage, choose a search-capable API model or configure a search service. Check source links, timestamps and location before relying on an answer.

[Dot welcome](docs/screens/dot.webp) · [API setup](docs/screens/api.webp) · [Sourced weather response](docs/screens/weather.webp) · [Voice transcript with source](docs/screens/call-sources.webp) · [Sign-in and registration](docs/screens/registration.webp)

## Get around

| Desktop | Phone |
| --- | --- |
| Use the sidebar to open a new chat, Dot, Space or Plugins. Choose **More → Customize sidebar** to add shortcuts. | Open the two-line menu for history. Use **Home**, **Dot** and **More** at the bottom of the screen. |
| Press **Ctrl / ⌘ + K** to search actions, chat titles and message text. Use **Ctrl / ⌘ + Shift + S** to collapse the sidebar. | Hold a tool in **More** to pin it. Keep up to two extra tabs. Hold a pinned tab to replace or unpin it. |
| Select **Instant** beside the microphone to adjust response effort. The **Oxygen** menu can restore the separate **Chat** and **Work** tabs. | Tap **Ask anything** to expand the composer and reveal effort, voice and temporary chat controls. |

| Phone home | More tools | Voice call |
| --- | --- | --- |
| ![Home](docs/screens/mobile.webp) | ![Tools and search](docs/screens/more.webp) | ![Full-screen voice call](docs/screens/mobile-call.webp) |

## Talk to Dot

1. Open Oxygen on HTTPS or localhost. Choose the **waveform** to start a voice chat, or select **Dot → Call**. Give your browser microphone access.
2. Speak when **Listening** appears. After a pause, Oxygen transcribes your speech, streams a reply and plays it aloud. **Settings → Voice** controls language, input and output devices, pause duration and optional interruption by speaking. Headphones help prevent feedback.
3. Use **Mute** to release microphone input or **Interrupt** to stop a reply. Drag the desktop call card by its header, or minimize and restore it on a phone.
4. The video button shares a camera or screen when supported. Each spoken question sends one frame to Oxygen and any connected vision provider. Avoid sensitive screens. **Stop sharing** returns to ordinary conversation and web research.
5. Toggle **CC** for captions. Open **Call transcript** for live text and source links. **End Call** saves a call card in the conversation. Reopen it to read or download the transcript. Switching to another chat ends the call.

If Dot mishears a name or place, check the transcript and repeat the question with a clear city name. For English on the free demo, select **Settings → Voice → Speech language → English** to enable an English vocabulary hint. Verify locations against the linked source.

The **microphone** beside the composer is for dictation. Confirm a recording to insert text, check the words, then send it. Calls require a saved chat because they keep a transcript.

![Desktop call card and transcript from a simulated microphone test](docs/screens/transcript.webp)

## Work with messages and files

- **Chat** streams answers and supports stop, retry, editing, prompt versions, read-aloud, feedback, sharing and archiving. Votes stay in your own account.
- **Temporary chat** ignores saved memories and instructions by default. Choose **Personalized** to use them for the current chat. **Save chat** copies completed text exchanges into history. Attachments and source cards stay out of that copy. External providers apply their own data policies.
- **Projects** group conversations. The plus menu opens file upload, Space, sketching, research, project selection and scheduled work. **Work history** tracks recent tasks on this device.
- **Space** organizes uploaded and generated files, including PDFs, Office documents, slides and spreadsheets. **Coding workspace** supports local project files, Git diffs and sandboxed JavaScript checks.
- **Settings** includes appearance, instructions, memory, voice, usage, storage, privacy and account security. The usage chart counts user messages over seven UTC days.

<details>
<summary>Explore the workspace screenshots</summary>

| Tools | Separate Work layout |
| --- | --- |
| ![Composer tools](docs/screens/tools.webp) | ![Work](docs/screens/work.webp) |
| **Space** | **Plugins** |
| ![Space files](docs/screens/space.webp) | ![Plugin directory](docs/screens/plugins.webp) |
| **Settings** | **Usage** |
| ![Settings](docs/screens/settings.webp) | ![Activity chart](docs/screens/usage.webp) |

[Voice settings](docs/screens/voice.webp) · [Mobile settings](docs/screens/mobile-settings.webp) · [Search](docs/screens/search.webp)

</details>

## Choose a runtime

| Runtime | Models and storage |
| --- | --- |
| [Free demo](https://bot-assistant-umarmukthar03.onrender.com/) | SmolLM2 135M, Whisper Tiny and eSpeak NG. Short context, one inference slot and temporary storage. |
| Local or Docker Compose | Ollama with Qwen, Whisper Base and local speech output. SQLite is kept on disk. Optional vision weights enable image understanding. |
| Personal APIs | Choose an available OpenAI or Gemini chat model per signed-in session. |
| Operator-managed APIs | Configure an OpenAI-compatible endpoint or Gemini through the [model guide](docs/INFERENCE.md). Providers may charge for usage and receive request data. Keep keys out of Git. |

Oxygen is an independent project. Small models can give inaccurate answers, mishear speech and struggle with long files. Calls use transcription, text generation and speech synthesis. The interface does not include ChatGPT subscriptions, continuous audio and video inference or OpenAI cloud workspaces. See [capabilities and limits](docs/KNOWN_LIMITATIONS.md).

## Run locally

Clone the repository and open its root directory.

```sh
git clone --branch main https://github.com/UMARMUKTHAR03/bot-assistant.git
cd bot-assistant
```

### Docker Compose

Install Docker with Compose. Allow enough space for the models and at least 8 GB of RAM for the local CPU setup.

```sh
cp .env.example .env
docker compose config -q
docker compose up -d --build
docker compose ps
```

Open [localhost on port 3000](http://127.0.0.1:3000/) after the model downloads finish. The database and Ollama models live in named volumes. Use `docker compose down` to stop the stack and retain the volumes.

### Windows

Install Python 3.12, Git and [Ollama](https://ollama.com/download/windows). Start Ollama, then run these commands from the repository in PowerShell.

```powershell
.\scripts\windows\setup.ps1
.\scripts\windows\start.ps1 -Accounts
```

Visit [localhost on port 8000](http://127.0.0.1:8000/). Use `.\scripts\windows\stop.ps1` to stop the app. The optional [download helper](scripts/windows/Save-Bot-Assistant.cmd) checks out or fast-forwards a clean copy under Downloads.

### Linux with Python

Use Python 3.12, Ollama, Chromium, Git, FFmpeg, Tesseract, Pango and Noto fonts. See the [Dockerfile](Dockerfile) for Debian packages.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
ollama pull qwen3:1.7b
mkdir -p models
curl -fL https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin -o models/ggml-base.bin
echo "465707469ff3a37a2b9b8d8f89f2f99de7299dac  models/ggml-base.bin" | sha1sum -c -
python app.py --accounts
```

Visit [localhost on port 8000](http://127.0.0.1:8000/). Account mode isolates user data under `data/`. Running `python app.py` on loopback opens the separate legacy single-user database.

## Repository guide

| Path | Contents |
| --- | --- |
| [app.py](app.py) | HTTP routes, streamed responses and process entry point |
| [backend/](backend/) | Accounts, conversations, storage, model adapters, speech, scheduling and files |
| [web/](web/) | HTML pages and icons, [JavaScript](web/js/) and [styles](web/css/) |
| [tests/](tests/) | Python unit and integration tests |
| [scripts/](scripts/) | Browser checks, backup, visual comparison and Windows utilities |
| [desktop/](desktop/) | Optional offline desktop screen guide and confirmed mouse action |
| [deploy/](deploy/) | Render launcher for the web process and its local inference server |
| [docs/](docs/) | [Architecture](docs/ARCHITECTURE.md), [models](docs/INFERENCE.md), [connectors](docs/CONNECTORS.md), [reference audit](docs/reference/feature-matrix.md) and [deployment](docs/DEPLOYMENT.md) |

## Verify a change

```sh
python -m unittest discover -s tests -v
for script in web/js/*.js; do node --check "$script" || exit 1; done
docker compose config -q
```

See the [test report](docs/TEST_REPORT.md) for live model, browser and microphone checks. Run browser scripts against a disposable local server because they create accounts, messages and files.

[MIT license](LICENSE)
