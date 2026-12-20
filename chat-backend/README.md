# Oxygen before-login · private Qwen3.5 4B live text chat

This checkpoint starts from before-login commit `de22b4518d555c8e566ca4c19019f9860e03e7ea` and extends private Qwen text chat with live generated deltas. The earlier complete-response checkpoint is unchanged. Plugins and the existing after-login workspace remain untouched. This source includes Mic capture/cancel lifecycle fixes while retaining the Large-v3 default. Account verification is a separate loopback-only test harness, not live sign-in. The checkout alone cannot generate text; the gateway must be running with a compatible local inference process.

```sh
cd chat-backend
npm install --ignore-scripts
node qwen-local.mjs /private/path/to/Qwen3.5-4B.gguf qwen3.5:4b 8778 0
```

In a second terminal, from the same directory, run `python -B serve.py --model-port 8778` and open the printed loopback URL on that machine. The example bridge uses 4 CPU threads and 4,096 tokens of context, and binds to loopback. This checkpoint was tested with the already cached Qwen3.5 4B GGUF (SHA-256 `a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50`). Model weights are not bundled. The included loopback bridge is required for live text. It labels its visible-response-only event stream so unverified providers fail closed. An exact model ID mismatch, missing provider marker or missing final stream record will not produce a completed reply.

- Start a chat by typing and sending. Successful replies contribute up to four recent in-memory turns; older pairs can be dropped to keep the local context bounded. No chat storage. Closing the page loses its history.
- Stop aborts the browser request and asks the service to cancel computation. Retry reuses the same question and context without adding a duplicate message. New Chat clears the visible thread and context. Offline, failure, or unsupported web search shows a message, not a pretend reply.
- Visible response fragments are forwarded as Qwen produces them. They are actual model callback output, not a complete answer replay. Only a finished response enters follow-up history. Stopped or interrupted turns are retryable. This is not hosted or a physical iPhone test. No network search, document parsing, image input, TTS, or AI voice is added.
- The default text-only launch does not load Whisper. To use the existing Mic on that same private origin, start the gateway with `--with-mic --mic-model-dir /private/path/to/WhisperLargeV3` and the voice backend's dependencies. Model defaults to Large-v3; use `--mic-device cpu` to explicitly select CPU. Loading both models will need additional resources. This switch is local and does not download models or deploy anything.
- Operator-only loopback service, not a public web server. Localhost is not an iPhone-accessible hosting URL.

**Verification:** From this directory, `python -B test_server.py` checks request and provider bounds with controlled responses. With the real Qwen CPU bridge and gateway running, `CHROMIUM_PATH=/path/to/chromium node test_browser.cjs` drives the actual Oxygen composer in headless Chromium; Playwright must already be installed. The gateway test covers streaming Unicode fragments and incomplete transport as well as existing origin, deadline and cancellation checks. The Chromium run checks live DOM updates, Stop/Retry/context/New Chat using actual local Qwen.

**Recorded private verification:** The real local Qwen composer displayed two distinct growing answer fragments while the turn was still active, before Stop. The gateway acknowledged Stop. Retry produced a genuine completed answer in 38.3 s without adding a duplicate message pair; a follow-up recovered the prior synthetic codeword; New Chat sent zero previous history and answered `6` to `2 + 4`. Chromium made no off-origin requests. Eight Chat gateway tests passed, including verified partial-before-completion, broken-stream handling, and refusal to replay a non-stream provider. Desktop Chromium only; no public deployment or physical phone test. Streaming changes when text appears, not model inference speed.
