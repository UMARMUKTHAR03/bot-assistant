# Oxygen

**[Open the hosted demo](https://bot-assistant-umarmukthar03.onrender.com/) · [Run locally](#run-locally) · [Architecture](#architecture) · [Test evidence](#verification)**

Oxygen is a Python web assistant with two ways in: try a question in the public guest chat, or run a private workspace on your own computer. The guest can turn a spoken question into an editable draft, extract text from a small file, and show sources for a web search. The local workspace keeps chat and files on disk and can use Ollama and Whisper without a cloud inference key.

| Choose this | What you need | Who processes the request? |
| --- | --- | --- |
| **[Hosted guest](https://bot-assistant-umarmukthar03.onrender.com/)** | A browser. Some actions require sign-in; enabled services and quotas vary. | Oxygen's server and the provider for the selected tool. No operator key is distributed to visitors. |
| **[Local workspace](docs/LOCAL_RUNTIME.md)** | Docker Compose or the Python setup below; a first download of the models. | Ollama handles chat and Whisper handles dictation on your computer. There is no cloud per-message quota for local inference. |
| **Local workspace + your API key** | A local account and your own supported OpenAI or Google Gemini key. | Your local server forwards selected data to **your** provider. That provider's usage limits and charges apply. |

### What to try

- **Chat:** ask a short question, then a follow-up in the same thread. Start a new chat for a different topic.
- **Dictate:** allow microphone access, speak a short phrase and press Stop. Review the draft before sending. Hosted guest transcription sends audio to a provider; local Whisper does not.
- **Search:** run a web search and open a returned source. For Deep Research, ask a comparison question and inspect the numbered excerpts. They are evidence to check, not a guarantee of accuracy or recency.
- **Files:** try a short, non-sensitive `.txt` file. In the guest parser, selecting the file is distinct from consenting to upload it. Don’t use confidential material to test a public demo.

### Browser preview

Fresh local screenshots of the integrated guest and authentication UI, using synthetic fixtures (not live provider calls or physical devices):

| Desktop guest | Phone login | Tablet supported tools |
| --- | --- | --- |
| ![Desktop guest chat](docs/screens/release-desktop-home.webp) | ![Phone-sized sign-in showing Oxygen identity](docs/screens/release-phone-login.webp) | ![Tablet-sized supported tools catalog](docs/screens/release-tablet-plugins.webp) |

### An example output

![Oxygen workspace answering a weather question about Chennai with a dated Open-Meteo source](docs/screens/weather.webp)

This **signed-in workspace** screenshot comes from [local QA with a disposable account](docs/TEST_REPORT.md). It shows a historical result, not today's weather or the current guest screen. [Workspace controls and more examples](docs/WORKSPACE.md).

## Features and limits

| Feature in this source tree | Scope / current verification boundary |
| --- | --- |
| Hosted chat and dictation | Groq-backed guest chat and speech have separate request limits. Fixture tests cover conversation isolation and an editable final transcript. A simulated microphone is not a physical-device test. |
| Guest search and research | Optional Tavily Basic provides links and snippets; an evidence brief can make a second search and return partial results. Groq interpretation is separate and requires explicit selection. A working source link does not prove every result is fresh. |
| Guest images | Optional Cloudflare Workers AI generates from a prompt. Unavailable, quota and retry states are separate from success. Fixture output does not verify today's live image generation or download. |
| Guest files | Optional stateless parser handles UTF-8 TXT/MD/CSV/JSON and text-bearing PDF, up to **2 MiB**. The bounded PDF worker uses POSIX resource controls. It does not run files, store guest uploads, send them to a model, or extract text from a scanned PDF via OCR. |
| Sign-in and workspace handoff | The hosted flow supports verified email and configured Google sign-in; phone-to-laptop QR approval is a separate flow. Provider, email-action return and mobile handoff require deployment-specific checks. Production Apple and SMS sign-in are not claimed. |
| Local chat, files and personal keys | Local accounts are separate from hosted accounts. Personal chat keys are held in the local server's memory per login, not committed to Git or saved in a chat. Logout/restart clears the connection. Web research and cloud speech are distinct opt-ins. |
| Local image output | Offline text posters are built in. An optional, default-off native SD 1.5 worker can load separately licensed, locally staged weights. Test fixtures cover routing, output validation and cancellation; **real image inference on physical hardware is not verified**. Image understanding is a separate capability. |
| Plugin directory | Listings, artwork and sign-in prompts are not proof of an installed connector or authorization to use it. Unconnected entries are informational; availability is explicit; publisher artwork is reviewed and other illustrations are Oxygen category artwork; see [connector scope](docs/CONNECTORS.md). |
| Signed-in conversations | Separate threads, rename/pin/archive/restore/delete, private branches and message versions, Temporary Chat and Study, one-shot Plan first, code-reader search/copy/text download and actual source lists. Local fixture verification is not a claim of a specific model subscription. |
| Workspace files and pages | Owner-scoped projects and files, search, private JSON/HTML text export, recoverable Trash, source-backed same-file editing, bounded version history, exact-revision passage notes and private child pages. Uploaded binaries use Edit copy; no public publishing or team coediting is implied. |
| Assistant tools | Configured speech and call transcript/recap, scheduled tasks/activity, browser read-only policies and explicitly selected screen/camera frames, device capability diagnostics. No native system-wide automation, paid Live Video or mailbox service claimed. |


See [verification](#verification) for the test workflow. Local browser tests use disposable Oxygen accounts and responsive viewports; they do not establish physical-device or live-provider availability. Oxygen is an independent project. Do not enter credentials if your browser reports a safety warning.

## Architecture

```mermaid
flowchart TB
  subgraph hosted[Hosted Oxygen]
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

## Source map

| Code | Responsibility |
| --- | --- |
| [Guest UI](before-login/), [guest build](scripts/build_unified_guest.mjs), [browser adapters](public-preview/) | Public navigation, composer, asset assembly and guest actions |
| [Guest API](public-text-backend/), [unified entry](backend/unified_entry.py) | Feature gates, bounded requests, files, providers and sign-in handoff |
| [Auth UI](unified-auth-ui/), [runtime wiring](backend/unified_runtime.py), [storage routing](backend/storage.py) | Firebase session exchange, configured providers, account storage |
| [Python server](app.py), [backend](backend/), [workspace UI](web/) | Workspace chats, files, local models, voice and optional personal API connections |
| [Checks](tests/), [scripts](scripts/), [Render packaging](Dockerfile.render) | Automated verification, readiness tools, build and deployment inputs |

Oxygen is independent of OpenAI and other providers. [Application license: MIT](LICENSE). Model weights, provider terms and third-party artwork have separate licenses or restrictions.
