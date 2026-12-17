# Application architecture

Python serves static HTML, JavaScript and CSS and handles JSON, audio, files and newline-delimited response streams. The backend owns model calls, permission checks and SQLite writes. No Node build is needed.

* `accounts.py` stores salted scrypt hashes and SHA-256 session digests. Random session cookies last seven days and carry HttpOnly and SameSite=Lax. HTTPS origins also receive Secure. Hosted POST requests require a matching Origin. Password rotation revokes other sessions. The registry maps account IDs to separate databases, project directories, schedulers and Chromium sessions.
* `app.py` and `assistant_state.py` migrate existing tables on startup. Per-user turn locks serialize generation. Saved request IDs support retry. Temporary context comes from the tab. Voice turns have a session and turn ID. A cancelled response can leave a transcript fragment without creating a completed exchange. Separate local Fernet keys protect configured provider secrets. Chat and file contents remain ordinary SQLite data.
* `scheduler.py` runs one worker per workspace. Times are UTC and displayed locally. Due work remains eligible until a transaction saves the outcome and advances the schedule. Failed jobs retry after one and two minutes. Pausing or deleting a task suppresses pending publication. Retries can repeat provider calls after a process crash. Run only one server per data directory.
* `research.py` retrieves source material. `model.py` routes inference. `browser_agent.py` uses a dedicated Chromium thread with hosted restrictions. `transcribe.py` runs isolated Whisper workers. `tts_engine.py` chooses speech output.
* `workspace_api.py` manages Space metadata and coding operations. Only a limited set of Git commands can run. Browser JavaScript tests execute in a disposable worker in a sandboxed frame. This is a personal workspace, unsuitable for arbitrary untrusted repositories.

## Public deployment

```mermaid
flowchart LR
  UI["Browser · HTML, CSS, JS"] -->|HTTPS| Edge["Render TLS"]
  Edge --> Server["app.py · HTTP server"]
  Server --> Login["accounts.py · sessions"]
  Login --> Registry[("accounts.sqlite3")]
  Server --> State["Account workspace"]
  State --> DB[("Per-user SQLite and files")]
  State --> Jobs["Scheduler"]
  State --> Router["model.py"]
  Router -->|loopback| CPU["llama.cpp · SmolLM2"]
  UI -->|16 kHz WAV| Edge
  Server --> STT["Whisper Tiny worker"]
  Server --> TTS["eSpeak NG worker"]
  TTS -->|WAV| Server
  Server -->|Text stream and audio via TLS| UI
```

The Docker image verifies the model downloads against pinned SHA-256 digests. The launcher starts llama.cpp on loopback, waits for its health check and then starts the account server. Render checks `/api/health`. An authenticated `/api/mic` request checks transcription readiness separately.

AudioWorklet captures mono samples in the browser. Voice activity detection ends a turn after about 900 ms of silence. Final transcription has priority over live previews. The browser sends the transcript as a voice turn, receives streamed text, and requests speech playback. A saved call uses session and turn identifiers to associate transcript entries. Mute releases input. End Call aborts active work and releases playback. Dictation history is held in the current tab. Saved text lives in the account workspace.

The free service has one inference slot and one transcription worker at a time. It has no attached persistent disk. For durable installations, preserve the account registry, per-user data and encryption keys together.
