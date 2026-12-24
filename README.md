# ChatTPG — Independent Multimodal AI Assistant

[![CI · Verify assistant](https://github.com/UMARMUKTHAR03/bot-assistant/actions/workflows/verify.yml/badge.svg)](https://github.com/UMARMUKTHAR03/bot-assistant/actions/workflows/verify.yml)
[![License · MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**[Open the hosted demo](https://bot-assistant-umarmukthar03.onrender.com/) · [Run locally](#run-locally) · [Architecture](#architecture) · [Test evidence](#verification) · [About the creator](#about-the-creator)**

ChatTPG (formerly Oxygen) is an independent, responsive AI workspace, not an OpenAI service, for chat, voice, research, files, projects and personal assistant workflows. The existing Oxygen technical identifiers and project URL are retained for compatibility. It offers a public hosted demo and a self-hosted workspace for visitors who want local inference and their own data.

- **Chat and voice:** streamed replies, contextual history, editable dictation, calls and transcripts.
- **Research and documents:** source links, evidence briefs, image or file inputs, projects, and Space for uploaded and generated files.
- **TOD and Skydive:** reminders, scheduled tasks, scoped browser assistance, and explicitly selected screen or camera frames.
- **Local-first option:** Ollama and Whisper on your own machine, or a personal OpenAI / Google Gemini API key in the local workspace.
- **Responsive design:** desktop and compact mobile-web layouts with keyboard, touch and accessible navigation. ChatTPG is a website, not the native ChatGPT iOS/Android app. See the [mobile web behavior and platform boundaries](docs/MOBILE_WEB.md).

| Choose this | What you need | Who processes the request? |
| --- | --- | --- |
| **[Hosted guest](https://bot-assistant-umarmukthar03.onrender.com/)** | A browser. Some actions require sign-in; enabled services and quotas vary. | ChatTPG's server and the provider for the selected tool. No operator key is distributed to visitors. |
| **[Your own deployed server](docs/DEPLOYMENT.md#provider-hosting)** | Operate an independent HTTPS ChatTPG instance and configure your own model key privately as the operator. | Your server and configured provider; each service uses its own quota and billing. |
| **[Local workspace](docs/LOCAL_RUNTIME.md)** | Docker Compose or the Python setup below; a first download of the models. | Ollama handles chat and Whisper handles dictation on your computer. There is no cloud per-message quota for local inference. |
| **Local workspace + your API key** | A local account and your own supported OpenAI or Google Gemini key. | Your local server forwards selected data to **your** provider. That provider's usage limits and charges apply. |

The shared hosted demo does not accept pasted visitor API keys. Your own server uses private operator environment settings; local personal connections are scoped to your login and device. The source also provides an experimental, default-off [official OpenRouter authorization](docs/CONNECTORS.md#experimental-openrouter-free-text-chat-default-off) for explicitly allowlisted verified test accounts, constrained to free text chat and short-lived session credentials. It is not a way to use a ChatGPT Plus subscription or paste an existing key.

### What to try

- **Chat:** ask a short question, then a follow-up in the same thread. Start a new chat for a different topic.
- **Dictate:** allow microphone access, speak a short phrase and press Stop. Review the draft before sending. Hosted guest transcription sends audio to a provider; local Whisper does not. Signed-in normal chat can explicitly choose the same reviewed shared free Groq speech service per recording (when enabled). Live drafts use the separate shared draft quota, up to a rolling six seconds; Stop produces one bounded final. Declining uses configured server-local Whisper only, and service failure does not silently switch providers. TOD calls retain their original speech route.
- **TOD call:** start the call inside TOD. For this call only, choose whether microphone listening and spoken replies may continue in other chats or browser tabs. Open TOD from the sidebar for Mute or End. In the call’s tab, Alt+Shift+M mutes; Alt+Shift+E ends. Only TOD stores the conversation; changing views stops camera/screen sharing. A browser or mobile OS can suspend background media. Closing the call tab ends the call.
- **Search:** run a web search and open a returned source. For Deep Research, ask a comparison question and inspect the numbered excerpts. They are evidence to check, not a guarantee of accuracy or recency.
- **Files:** try a short, non-sensitive `.txt` file. In the guest parser, selecting the file is distinct from consenting to upload it. Don’t use confidential material to test a public demo.

## Screenshots and example output

These are actual rendered web screens from an earlier Oxygen / Chat TPG release, captured using disposable local fixtures; their labels may predate the current ChatTPG / TOD naming. the phone examples are responsive Chromium browser viewports, not a physical phone or the native app. Inference and call media in the examples are synthetic. No production credentials or personal conversations are included.

| Guest home | Phone-sized sign-in |
| --- | --- |
| ![ChatTPG guest home](docs/screens/release-desktop-home.webp) | ![ChatTPG independent sign-in](docs/screens/release-phone-login.webp) |

| Desktop workspace | Phone workspace |
| --- | --- |
| ![Desktop ChatTPG workspace](docs/screens/native-desktop-home.webp) | ![Compact ChatTPG workspace](docs/screens/native-phone-home.webp) |

[Composer tools](docs/screens/native-desktop-tools.webp) · [Sample response](docs/screens/native-desktop-output.webp) · [Dot call](docs/screens/native-phone-call.webp)

See [screenshot provenance and recreation](docs/screens/README.md).

## Features and limits

| Feature in this source tree | Scope / current verification boundary |
| --- | --- |
| Hosted chat and dictation | Groq-backed guest chat and speech have separate limits. Explicit guest Voice can take successive bounded turns without sign-in after a visible consented Start: speech-pause completion, optional local device playback, mute, interrupt and End. It is not full-duplex calling. Fixture tests cover conversation isolation, editable transcripts, silence, cancellation and playback handoff. Physical microphones and live providers still require verification. |
| Guest search and research | Optional Tavily Basic provides links and snippets; an evidence brief can make a second search and return partial results. Groq interpretation is separate and requires explicit selection. A working source link does not prove every result is fresh. |
| Guest images | Optional Cloudflare Workers AI generates from a prompt. Unavailable, quota and retry states are separate from success. Fixture output does not verify today's live image generation or download. |
| Guest files | Optional stateless parser handles UTF-8 TXT/MD/CSV/JSON and text-bearing PDF, up to **2 MiB**. The bounded PDF worker uses POSIX resource controls. It does not run files, store guest uploads, send them to a model, or extract text from a scanned PDF via OCR. |
| Sign-in and workspace handoff | The hosted flow supports verified email and configured Google sign-in; phone-to-laptop QR approval is a separate flow. Provider, email-action return and mobile handoff require deployment-specific checks. Production Apple and SMS sign-in are not claimed. |
| Local chat, files and personal keys | Local accounts are separate from hosted accounts. Personal chat keys are held in the local server's memory per login, not committed to Git or saved in a chat. Logout/restart clears the connection. Web research and cloud speech are distinct opt-ins. |
| Local image output | Offline text posters are built in. An optional, default-off native SD 1.5 worker can load separately licensed, locally staged weights. Test fixtures cover routing, output validation and cancellation; **real image inference on physical hardware is not verified**. Image understanding is a separate capability. |
| Plugin directory | Listings, artwork and sign-in prompts are not proof of an installed connector or authorization to use it. Unconnected entries are informational; availability is explicit; publisher artwork is reviewed and other illustrations are ChatTPG category artwork. Registered guest tool selection can return to its authenticated detail after sign-in without connecting anything. Experimental Google Drive Picker authorization remains default-off; see [connector scope](docs/CONNECTORS.md). |
| Signed-in conversations | Separate threads, rename/pin/archive/restore/delete, private branches and message versions, Temporary Chat and Study, one-shot Plan first, code-reader search/copy/text download and actual source lists. Local fixture verification is not a claim of a specific model subscription. |
| Workspace files and pages | Owner-scoped projects and files, search, private JSON/HTML text export, recoverable Trash, source-backed same-file editing, bounded version history, exact-revision passage notes and private child pages. Uploaded binaries use Edit copy; no public publishing or team coediting is implied. |
| Assistant tools | Distinct Chat Voice and TOD call presentation over the configured speech pipeline, transcript/recap, scheduled tasks/activity, browser read-only policies, locally frozen and explicitly reviewed screen/camera frames, confirmed first-party ChatTPG actions, and device capability diagnostics. No native system-wide automation, paid Live Video or mailbox service claimed. |


See [verification](#verification) for the test workflow. Local browser tests use disposable ChatTPG accounts and responsive viewports; they do not establish physical-device or live-provider availability. ChatTPG is an independent project. Do not enter credentials if your browser reports a safety warning.

## Architecture

```mermaid
flowchart TB
  subgraph hosted[Hosted ChatTPG]
    B[Browser] --> R[Render: Python HTTP server]
    R --> G[Guest API: feature gates and quotas]
    G --> P[Groq: chat and speech]
    G --> I[Cloudflare: optional images]
    G --> T[Tavily: optional search and research]
    G --> F[Bounded file parser]
    B --> A[Firebase Authentication]
    A -->|ID token via browser| R
    R --> W[Session and account workspace]
    W --> S[Turso / libSQL when durable storage is configured]
  end
  subgraph local["Visitor's computer"]
    LB[Browser on loopback] --> L[Local Python account workspace]
    L --> DB[Local SQLite and files]
    L --> O[Ollama chat and Whisper dictation]
    L --> D[Optional local diffusion worker]
  end
  L -->|Explicit personal connection| K[OpenAI or Google Gemini]
```

The hosted guest service and the signed-in workspace share a site, not necessarily a model or storage path. In durable hosted mode the registry assigns a separate database to an account; the ephemeral Render filesystem is **not** durable storage. A local clone needs neither Firebase nor Turso. See [architecture details](docs/ARCHITECTURE.md), [deployment and backup](docs/DEPLOYMENT.md), and [local data boundaries](docs/LOCAL_RUNTIME.md).

**Quotas and privacy:** shared demo limits protect operator-owned capacity; provider limits can still apply, and a failed attempt can count toward a local limit. There is no promise of unlimited online use or an automatic paid fallback. A guest file is processed on the server after consent; local parsing means it is not forwarded to a third-party model, not that it stayed in the browser. With a personal API connection, relevant prompts, context and attachments may leave the visitor's computer. Keep keys, private files and recordings out of Git and demo screenshots.

## Run locally

For repository visitors who want their own installation. No local installation is needed to try the hosted link. The [visitor guide](docs/LOCAL_RUNTIME.md) covers readiness checks, BYOK and optional native images.

```sh
git clone --branch main https://github.com/UMARMUKTHAR03/bot-assistant.git
cd bot-assistant
```

### Docker Compose

On Windows, macOS or Linux, install Docker with Compose. Allow disk space for model downloads and at least 8 GB RAM for the basic CPU configuration; this is not a guarantee of model speed or sufficient memory for diffusion.

```sh
docker compose config -q
docker compose up -d --build
docker compose ps
```

After model downloads finish, open [the local workspace](http://127.0.0.1:3000/) and register a **local** account. `docker compose down` stops it and retains the named volumes. An `.env` file is optional for overrides; never copy secrets from a hosted deployment.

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
python app.py --accounts --host 127.0.0.1
```

Visit [localhost on port 8000](http://127.0.0.1:8000/). Account mode isolates user data under `data/`. Running `python app.py` on loopback opens the separate legacy single-user database.

## Verification

[CI configuration](.github/workflows/verify.yml) · [Workspace verification report](docs/TEST_REPORT.md) · [Guest provider checks](docs/reference/next-provider-diagnosis.md) · [Auth acceptance notes](docs/reference/next-auth-diagnosis.md) · [Integrated local QA report](docs/reference/next-integrated-qa.md)

```sh
python -m unittest discover -s tests -v
node --test tests/test_email_action_return.mjs
docker compose config -q
```

Run integration/browser fixtures against **disposable local data**, not production accounts. Source and fixture checks establish behavior at the tested revision; real provider calls after cooldown, physical mobile sign-in/QR, microphone behavior and release-specific UI still need separate acceptance. A green test does not deploy anything. The [known limitations](docs/KNOWN_LIMITATIONS.md) describe workspace boundaries.

## Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | HTML, CSS, JavaScript, browser media APIs, responsive web UI |
| Backend | Python HTTP server, bounded parser and model/speech adapters |
| Model and speech | Ollama, whisper.cpp, configured Groq integration; optional personal OpenAI and Gemini connections in local mode |
| Storage and identity | SQLite locally; configured Turso/libSQL durable hosted workspace; Firebase Authentication for hosted sign-in |
| Research and images | Optional Tavily, Cloudflare Workers AI, local image generation worker |
| Delivery and quality | Docker / Compose, GitHub Actions, Playwright browser tests, Render |

## Source map

The repository keeps application entry points and Docker configuration at the root, with related sources grouped by responsibility.

```text
bot-assistant/
├── app.py              # Python server entry point
├── backend/            # Accounts, inference, storage, assistant and tools
├── web/                # Signed-in workspace UI
├── guest/              # Guest, sign-in and public-preview source families
│   ├── before-login/           # Guest UI and catalog source
│   ├── public-preview/         # Static build and public browser adapters
│   ├── public-text-backend/    # Public API adapters
│   ├── oxygen-private-preview/ # Reviewed overlay and pilot transports
│   └── unified-auth-ui/        # Firebase sign-in, QR and provider artwork
├── desktop/            # Local desktop helper
├── deploy/             # Hosting launcher
├── docs/               # Guides, screenshots and QA references
├── scripts/            # Build, setup and maintenance tools
└── tests/              # Automated and browser acceptance tests
```

The generated `public-preview-dist/` directory stays at the root for packaging; it is ignored by Git. The internal source relocation does not alter public links or API routes.


| Code | Responsibility |
| --- | --- |
| [Guest UI](guest/before-login/), [guest build](scripts/build_unified_guest.mjs), [browser adapters](guest/public-preview/) | Public navigation, composer, asset assembly and guest actions |
| [Guest API](guest/public-text-backend/), [unified entry](backend/unified_entry.py) | Feature gates, bounded requests, files, providers and sign-in handoff |
| [Auth UI](guest/unified-auth-ui/), [runtime wiring](backend/unified_runtime.py), [storage routing](backend/storage.py) | Firebase session exchange, configured providers, account storage |
| [Python server](app.py), [backend](backend/), [workspace UI](web/) | Workspace chats, files, local models, voice and optional personal API connections |
| [Checks](tests/), [scripts](scripts/), [Render packaging](Dockerfile.render) | Automated verification, readiness tools, build and deployment inputs |

## About the creator

**Umar Mukthar** is an AI/ML and software developer interested in building practical multimodal assistants, document intelligence and full-stack web applications.

[GitHub](https://github.com/UMARMUKTHAR03) · [Portfolio](https://umar-mukthar.is-a.dev/)

This project explores an independent assistant across hosted and self-hosted environments, with a focus on responsive interaction, transparent provider limits and account privacy. It is not affiliated with OpenAI or other listed providers.

**License:** [MIT](LICENSE) for the application code. Model weights, provider terms and third-party artwork have separate licenses or restrictions.
