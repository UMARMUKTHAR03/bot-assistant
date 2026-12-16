# Local Assistant

A Windows-first browser chat with local SQLite history. Real replies use local Ollama (`qwen3:1.7b` by default) and local `whisper.cpp` on this PC.

## Start

Run this command from the project folder in PowerShell:

```powershell
python app.py
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Press Ctrl+C in PowerShell to stop.

With Ollama running, the app warms up and uses `qwen3:1.7b` by default. On a fresh setup, install and start [Ollama for Windows](https://ollama.com/download/windows) and run `ollama pull qwen3:1.7b` if needed. Pass `--model` to use another installed Ollama chat model, or `--mock` to use simulated replies in `assistant-mock.sqlite3` instead of `assistant.sqlite3`.

## Composer, Dictation & Calls

- **Composer**: Single row with **+ → Attach files**, an auto-expanding text box (10+ visible lines before scrolling, bounded to viewport space on mobile), **Dictate** mic button, and **Send / Stop**. Click **Stop** while Sending/Thinking to abort pending generation cleanly. Each sent message supports **Copy**, and user messages support inline **Edit** and explicit **Resubmit** without altering unrelated history.
- **Dictation**: Clicking the composer mic shows a live audio waveform inside the same composer with compact **Cancel (×)** and **Confirm (✓)** icon buttons. Long dictation sessions stream bounded <=25-second audio chunks to `/api/transcribe` so browser memory stays bounded without a 1-minute UX cutoff, appending the editable draft without losing prior text.
- **Calls**: On desktop, **Call** opens a compact active call card (avatar, name, timer, **Mute**, **End Call**) separate from **Profile** (**Call**, **Slack** status modal, **Browser**, **Recent activity**), while typed chat remains usable. On mobile, calls open full-screen with **Minimize**, system **Audio**, **Mute**, **End**, and a top minimized bar that restores the active call and timer. **End Call** immediately stops audio. Voice turns stay out of typed chat; completed voice exchanges generate a factual **Call ended** recap saved in SQLite. If the browser has no local TTS voice for the reply's language, the call card explains briefly and displays the text rather than speaking in the wrong language.

## Attachments

Open **+ → Attach files** to attach up to 5 files (up to 25 MiB each) with removable file chips. Extraction runs locally on your PC:

- **Text & code**: `.txt`, `.md`, `.markdown`, `.csv`, `.tsv`, `.json`, `.log`, `.yaml`, `.yml`, `.xml`, `.html`, `.htm`
- **Documents**: `.pdf` (`pypdf`, selectable text; scanned image-only PDFs report an explicit error), `.docx` (`python-docx`), `.xlsx` (`openpyxl`), `.pptx` (`python-pptx`)
- **Images**: `.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.gif` (Pillow validation + local Windows OCR via `Windows.Media.Ocr`; images without text note that no local vision model is installed)
- **Audio & Video**: `.wav`, `.mp3`, `.m4a`, `.ogg`, `.flac`, `.aac`, `.wma`, `.mp4`, `.mov`, `.avi`, `.mkv`, `.webm` (local audio extraction via Windows `MediaTranscoder` + `whisper-cli.exe` speech transcription, plus OpenCV keyframe sampling + Windows OCR for video)

## Setup & Tests

On 64-bit Windows, microphone transcription uses `whisper/whisper-cli.exe` (v1.8.4) and `models/ggml-base.bin`. Add `--mic-test` for simulated microphone transcripts.

Run the unit test suite:

```powershell
python -m unittest discover -s tests -v
```
