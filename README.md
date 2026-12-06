# Local Assistant

A Windows-first browser chat with local SQLite history. Python 3.13 is the only runtime dependency for mock mode. Real replies use Ollama on this PC.

## Start

Run this command from the project folder in PowerShell.

```powershell
python app.py
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Press Ctrl+C in PowerShell to stop.

With Ollama running, the app automatically uses the installed `qwen3:1.7b` model. On a fresh setup, install and start [Ollama for Windows](https://ollama.com/download/windows). If the model is missing, run `ollama pull qwen3:1.7b` in PowerShell and reload the page. To use a different installed chat model, add `--model` followed by the tag from `ollama list` to the start command.

Add `--mock` to the start command to try the chat with simulated replies. Real chats are stored in `assistant.sqlite3`. Mock chats are stored separately in `assistant-mock.sqlite3`. Each mode reloads its chat history on restart.

## Microphone

In Chrome or Edge, click **Mic**, allow microphone access if prompted, then speak. Click **Stop** to transcribe. The active input name and level appear while you record. Pauses are fine up to the 60-second recording limit. **Cancel** or Esc discards the recording or pending transcript. Transcripts are appended to the editable draft for review. Audio stays in memory and goes only to the local server and transcription process.

**Live transcript** shows provisional text from the most recent eight seconds. If local preview takes too long, click **Stop** to transcribe the full recording.

On 64-bit Windows, microphone transcription needs these two files. The combined download is **152,030,233 bytes** (about 152 MB).

- The whisper.cpp v1.8.4 CPU ZIP is **4,078,768 bytes**. Extract it so `whisper-cli.exe` and the bundled DLLs are together in the project's `whisper` folder. [whisper-bin-x64.zip](https://github.com/ggml-org/whisper.cpp/releases/download/v1.8.4/whisper-bin-x64.zip)
- The multilingual base model is **147,951,465 bytes**. Save it as `models/ggml-base.bin` in the project. [ggml-base.bin](https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin)

Restart the app with the normal start command. If the files are elsewhere, pass their paths with `--whisper-exe` and `--whisper-model`. The adapter detects the spoken language and transcribes it in that language.

Add `--mic-test` to the start command to exercise the microphone flow with a clearly labeled simulated transcript. It uses the browser's microphone without requiring whisper.cpp or a model.
