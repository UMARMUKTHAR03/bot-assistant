# Local Assistant

A Windows-first browser chat with local SQLite history. Python 3.13 is the only runtime dependency for mock mode. Real replies use Ollama on this PC.

## Start

Run this command from the project folder in PowerShell.

```powershell
python app.py
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Press Ctrl+C in PowerShell to stop.

For real replies, install and start [Ollama for Windows](https://ollama.com/download/windows). Run `ollama pull qwen2.5:3b` in PowerShell and reload the page. To use a different installed chat model, add `--model` followed by the tag from `ollama list` to the start command.

Add `--mock` to the start command to try the chat with simulated replies. Real chats are stored in `assistant.sqlite3`. Mock chats are stored separately in `assistant-mock.sqlite3`. Each mode reloads its chat history on restart.
