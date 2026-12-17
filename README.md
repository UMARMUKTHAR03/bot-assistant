# Oxygen · Bot Assistant

A Python and SQLite assistant with chat, a Work composer, a customizable assistant called Dot, calls, local file tools, scheduled tasks and an isolated browser panel. The project keeps its own Oxygen identity. It is independent of OpenAI's ChatGPT service and account system.

## Windows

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
