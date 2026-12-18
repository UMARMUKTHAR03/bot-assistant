# BOT ASSISTANT · Oxygen

[Open the web app](https://bot-assistant-umarmukthar03.onrender.com/) · [Architecture](ARCHITECTURE.md) · [Feature audit](artifacts/feature-matrix.md) · [Setup and deployment](DEPLOYMENT.md) · [Tests](TEST_REPORT.md)

Oxygen is a personal assistant for conversations, files and scheduled work. Dot is the voice and chat assistant within the app. Create an account to keep separate conversations, projects, preferences and call transcripts.

> **Free hosting** — Render can take time to wake up. Its temporary disk can lose all accounts and files on restart or deployment. Use a unique password and avoid sensitive material. Use local storage with backups for anything you need to keep.

![Oxygen desktop with Chat, Work, sidebar and composer](docs/screens/desktop.webp)

## Talk to Dot

1. Open the HTTPS site in a full browser. Choose **Dot → Call** or the waveform beside the microphone on a new chat. Grant microphone access.
2. Wait for **Listening**, speak, then pause. The card shows transcription, thinking and playback. Drag its header on desktop. On mobile you can minimize and restore the call.
3. Open **Call transcript** to follow the conversation. Use **Interrupt** to stop a reply or **Mute** to stop capture. **End Call** releases the microphone. Select the completed call to read it again.
4. For dictation, tap the microphone in the composer. Confirm to insert the words into your draft, then edit before sending.

If recognition is poor, select a language under **Settings → Voice** and check the input device. The free build uses a small multilingual model. Accuracy varies with language, background noise and recording length. Calls are in-app conversations with the assistant.

| Mobile chat | Full-screen call |
| --- | --- |
| ![Mobile chat composer](docs/screens/mobile.webp) | ![Mobile call with Audio, Mute and End Call](docs/screens/mobile-call.webp) |

![Spoken question, answer and live transcript](docs/screens/transcript.webp)

## Explore the workspace

| Area | What you can do |
| --- | --- |
| Chat | Attach documents, search history, use temporary conversations and read answers aloud |
| Work | Group chats by project, create files, schedule reminders and follow task history |
| Space | Organize files, edit spreadsheet data and export documents |
| Dot | Customize the assistant, manage memory, dictate and reopen call transcripts |
| Coding | Edit local project files, review Git changes and run isolated JavaScript checks |
| Settings | Adjust voice, appearance, privacy and account security |

![Composer attachment and research tools](docs/screens/tools.webp)

<details>
<summary>More screenshots from the local account build</summary>

| Work | Space |
| --- | --- |
| ![Work composer](docs/screens/work.webp) | ![File gallery](docs/screens/space.webp) |
| **Plugins** | **General settings** |
| ![Plugins](docs/screens/plugins.webp) | ![Settings](docs/screens/settings.webp) |

[Voice settings](docs/screens/voice.webp) · [Mobile settings](docs/screens/mobile-settings.webp)

</details>

## Choose a runtime

| Capability | Free web app | Local setup |
| --- | --- | --- |
| Chat | SmolLM2 135M, short context | Ollama with Qwen or a configured provider |
| Voice | Quantized Whisper Tiny and eSpeak NG | Whisper Base and available system voices |
| Files and accounts | Temporary SQLite | SQLite in your data directory |
| Browser and vision | No bundled Chromium or vision model | Install Chromium and compatible vision weights |

Third-party connections need credentials. Some services have their own fees. See [known limitations](KNOWN_LIMITATIONS.md) before using a workflow with real data. Oxygen is independent of ChatGPT and uses separate accounts.

## Windows

[Download the main branch ZIP](https://github.com/UMARMUKTHAR03/bot-assistant/archive/refs/heads/main.zip) or install Git for Windows and run the following in PowerShell to create a Git checkout in an empty destination.

```powershell
git clone --single-branch --branch main https://github.com/UMARMUKTHAR03/bot-assistant.git "$env:USERPROFILE\Downloads\BOT ASSISTANT"
```

For a clean existing checkout, [Save-Bot-Assistant.cmd](Save-Bot-Assistant.cmd) can switch to main and fast-forward it. The script stops if there are uncommitted changes or unrelated history. Review the script before running it.

Install Python 3.12 and Ollama, start Ollama, and run these PowerShell commands in this directory.

```powershell
.\setup.ps1
.\start.ps1 -Accounts
```

Open http://127.0.0.1:8000/ and create an account. Use `.\stop.ps1` to stop this app. Omit `-Accounts` only for the original single-user local database. Keep a backup and matching encryption key before upgrading. Never use the mock database for real accounts.

## Linux

Use Python 3.12. Install Ollama, Chromium, Git, FFmpeg, Tesseract, Pango and Noto fonts. The Dockerfile lists Debian packages.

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

Use `python app.py` on loopback for legacy single-user operation. A non-loopback host automatically requires login. Account mode always uses its own directory and never imports the legacy database into the first account.

## Using the app

* **New chat** starts a draft. The first completed turn saves a conversation. The temporary chat icon keeps text turns in the tab and excludes saved memory. Use a saved chat for generated files.
* **Work** combines the composer with projects, files, plugins, history and tasks. Schedule reminders or summaries. Turn on online research before scheduling research or monitoring.
* **Dot** opens a persistent assistant. Use the profile's Customize tab for the browser. Take over to interact and hand control back before asking for a summary.
* **Space** stores files. Create Office documents, PDFs, text files and other formats from the Create menu. Open **More → Coding workspace** for isolated local Git repositories, reviewable diffs, syntax checks and sandboxed JavaScript.
* **Plugins → Skills** manages instructions. See [connector setup](CONNECTORS.md) for scoped provider credentials and [inference](INFERENCE.md) for models.
* **Account → Settings** includes appearance, voice devices, security, privacy and storage. Microphones require HTTPS or localhost.

See [deployment](DEPLOYMENT.md), [test results](TEST_REPORT.md), [limitations](KNOWN_LIMITATIONS.md) and the [feature matrix](artifacts/feature-matrix.md).
