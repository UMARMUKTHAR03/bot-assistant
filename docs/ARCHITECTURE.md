# Application architecture

See the [hosted and local architecture diagram](../README.md#architecture) for both entry points. Python serves HTML, JavaScript and CSS and handles JSON, audio, files and streamed responses. Running the native local workspace does not require Node; the unified Render image **does** use Node at build time to assemble guest assets and bundle the Firebase client.

## Hosted guest and sign-in

- [Guest runtime wiring](../backend/unified_runtime.py) enables only matching built/runtime feature flags. The public [guest handlers](../guest/public-text-backend/) route guest chat and dictation to Groq, optional image prompts to Cloudflare Workers AI, optional source queries to Tavily, and consented file bytes to an in-process or bounded subprocess parser. A research brief returns source excerpts even without AI synthesis; optional interpretation is scoped to the question and selected excerpts.
- The Firebase client obtains an ID token; the server verifies it and establishes an Oxygen session for the linked account. Browser possessing a token alone is not authorization to open another workspace. Email returns and QR approval have separate checks. [Auth details](reference/next-auth-diagnosis.md).
- The [storage router](../backend/storage.py) uses local SQLite by default. Its explicitly configured durable libSQL mode obtains a registry and per-owner database slots; startup checks the expected durable configuration. Do not infer which storage mode a running deployment uses from the homepage or the live URL.

## Account workspace and local runtime

* `backend/accounts.py` stores salted scrypt hashes and SHA-256 session digests. Random session cookies last seven days and carry HttpOnly and SameSite=Lax. HTTPS origins also receive Secure. Hosted POST requests require a matching Origin. Password rotation revokes other sessions. The registry maps account IDs to separate databases, project directories, schedulers and Chromium sessions.
* `app.py` and `backend/assistant_state.py` migrate existing tables on startup. Per-user turn locks serialize generation. Saved request IDs support retry. Temporary context comes from the tab. Voice turns have a session and turn ID. A cancelled response can leave a transcript fragment without creating a completed exchange. Separate local Fernet keys protect configured provider secrets. Chat and file contents remain ordinary SQLite data.
* `web/js/vision.js` owns browser media streams. `web/js/skydive.js` handles the floating panel, explicit in-app actions and frame annotations. `backend/screen_guide.py` validates one submitted image and routes it to text recognition or the selected provider. The frame stays outside message storage. The separately launched `desktop/skydive.py` shares the offline text locator in `backend/screen_text.py`. It has no server connection.
* `web/js/dot.js` provides task review, a visible-tab delivery check and local calendar and email exports. `backend/attachments.py` extracts email text without fetching embedded resources.
* `backend/scheduler.py` runs one worker per workspace. Times are UTC and displayed locally. Due work remains eligible until a transaction saves the outcome and advances the schedule. Failed jobs retry after one and two minutes. Pausing or deleting a task suppresses pending publication. Retries can repeat provider calls after a process crash. Run only one server per data directory.
* `backend/providers.py` holds expiring personal keys by signed-in session. A revision header guards model, microphone and speech requests. Only the current request receives the chosen provider adapter. Search streams withhold the answer until source metadata arrives.
* `web/js/platform.js` handles install prompts and platform hints. `web/js/sw.js` provides the offline notice for failed navigation and leaves authenticated responses uncached.
* `backend/research.py` retrieves source material. `backend/model.py` routes inference. `backend/browser_agent.py` uses a dedicated Chromium thread with hosted restrictions. `backend/transcribe.py` runs isolated Whisper workers. `backend/tts_engine.py` chooses speech output.
* `backend/workspace_api.py` manages Space metadata and coding operations. Only a limited set of Git commands can run. Browser JavaScript tests execute in a disposable worker in a sandboxed frame. This is a personal workspace, unsuitable for arbitrary untrusted repositories.

The unified hosted runtime exposes an authenticated, consent-marked normal-chat dictation option only when the existing free Groq plan review flag is enabled. It reuses the exact guest draft/final limiter instances and fixed speech transport; accepted audio is bounded and only audio/language reach that transport, not workspace history or credentials. It is independent of TOD/call transcription, never automatically falls back to a paid provider, and requires exact account context/origin. Local deployment and disabled configurations continue using their existing speech adapter.

* `backend/conversations.py` searches unlocked history in the active account and computes seven-day UTC activity counts. Saving a temporary chat validates the order of all messages and commits the new conversation and its text together.
* `web/js/shell.js` and `web/js/mobile.js` use the same composer, message stream and call state. The compact phone navigation starts at 42rem and below. The HTTP server maps public URLs to an explicit list of scripts and styles in `web/js/` and `web/css/`.

## Embedded workspace runtime (not the guest provider path)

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
  Server -->|Optional session key| Personal["OpenAI or Gemini"]
  Router -->|loopback| CPU["llama.cpp · SmolLM2"]
  UI -->|16 kHz WAV| Edge
  Server --> STT["Whisper Tiny worker"]
  Server --> TTS["eSpeak NG worker"]
  TTS -->|WAV| Server
  Server -->|Text stream and audio via TLS| UI
```

The Docker image verifies the model downloads against pinned SHA-256 digests. With the embedded provider selected, the launcher starts llama.cpp on loopback, waits for its health check and then starts the account server. With other provider modes it starts the Python server directly. Render checks `/api/health`. An authenticated `/api/mic` request checks transcription readiness separately.

AudioWorklet captures mono samples in the browser. Voice activity detection ends a turn after a pause of 550, 900 or 1,600 ms. Final transcription has priority over live previews. The browser sends the transcript as a voice turn, receives streamed text, and requests speech playback. A saved call uses session and turn identifiers to associate transcript entries. Optional interruption detection listens locally during playback. Sustained sound stops playback and passes the last half second of samples into the next turn. Use headphones to limit acoustic feedback. Mute releases input. End Call aborts active work and releases playback. Dictation history is held in the current tab. Saved text lives in the account workspace.

The constrained embedded workspace profile uses one inference slot and one transcription worker at a time; this does not describe the remote guest API quotas. On Render, SQLite on the service filesystem alone is temporary. A durable installation uses a verified external database or a persistent volume with backups. Preserve the registry, per-owner state and required key material together. [Local visitor modes](LOCAL_RUNTIME.md) also cover default-off, disk-model diffusion and per-session personal keys.
