# Oxygen before-login Whisper dictation server

This connects the existing Oxygen-branded before-login composer to a Whisper
server. It does **not** add AI chat, speaking replies, real sign-in, or provider
connections. The static site can still open normally; Mic explains that it is
unavailable unless the server supplies an exact-origin capability marker.
 
## Run
Requires Python 3.10–3.12 on the initial reference platform (Linux x86-64)
and enough memory for one prewarmed model. For CUDA, follow
[faster-whisper's GPU requirements](https://github.com/SYSTRAN/faster-whisper#gpu):
compatible NVIDIA GPU, CUDA 12/cuBLAS and cuDNN 9 runtime for the pinned
CTranslate2 build. Use a trusted user-owned server; no paid hosting is set up.

```sh
python3 -m venv voice-backend/.venv
. voice-backend/.venv/bin/activate
python -m pip install -r voice-backend/requirements.txt
python voice-backend/server.py
```

Open the printed localhost address. The default is the actual
[Whisper Large-v3 CT2 conversion](https://huggingface.co/Systran/faster-whisper-large-v3)
on CUDA. Explicit `--model large-v3-turbo` selects the separately pinned
[Turbo CT2 conversion](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo);
it is never selected automatically. `--device cpu` explicitly uses int8;
do not expect live latency on a low-resource CPU. The first run downloads the
chosen public model. An optional `--model-dir` accepts operator-verified local
CT2 files for the matching model; never commit the weights. No speech is
sent to a remote inference API.

## Private HTTPS hosting
Serve the existing front page and Mic API at the **same top-level HTTPS origin**
and keep the backend loopback-only behind an access-restricted reverse proxy
that preserves the original Host. Set a unique, long owner password securely in
`OXYGEN_MIC_PASSWORD` (24 or more random ASCII characters, no colon; never put
it in Git, a URL, or chat). The user is `oxygen`. Configure the proxy to disallow
plain HTTP access to the service except redirect, keep upstream private, and
pass the actual Origin without rewriting it. Example backend invocation:

```sh
python voice-backend/server.py --origin https://voice.example.com --port 8000
```

Direct TLS is also supported with `--tls-cert` and `--tls-key`. Without those
flags, the server never binds outside loopback. Host the website on the same
origin as the API; static hosting alone is not the inference backend. Keep
authorization and exact Origin checks enabled. Do not send personal audio until
owner-only access, public fixture timing, and physical iPhone Safari have been
verified. No claim is made that a free static/serverless plan can run Large-v3.

## What “live” means here
The browser resamples microphone input to 16 kHz mono PCM, sends bounded chunks,
and sees revisable partial text from rolling re-decodes. It is not a native
streaming Whisper model. A single worker coalesces partials; actual speed
depends on compute and must be measured. Stop requests final text; Confirm
adds it to an editable draft without sending; Cancel discards the draft
addition and clears the recording session. Audio is not written to disk or
logged by this service. An inference already running when canceled may finish
in RAM; its result is ignored.

## Tests and verification status
`python voice-backend/test_server.py` tests the actual HTTP contract with
deterministic fake inference. `test_browser.cjs` additionally checks the
browser capture path using a licensed public 16 kHz WAV through Chromium's
virtual capture. Install Playwright separately for the optional browser test,
use the supplied loopback fixture server, and set `OXYGEN_PUBLIC_MIC_FIXTURE`.
These tests do not prove real model accuracy/latency, hosted availability, or
physical iPhone Safari support.
