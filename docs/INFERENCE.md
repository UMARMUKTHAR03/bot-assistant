# Model and research operations

This guide describes the **account workspace** model router. For public guest chat/mic, Images, Web Search and Deep Research, see the [separate hosted provider path](../README.md#architecture).

## Local setup

Install Ollama, start it, and run these commands on the same machine as the Python application.

```sh
ollama pull qwen3:1.7b
ollama pull qwen3:0.6b
ollama pull qwen3-vl:2b
```

The first model is the default. The second offers a smaller CPU option. The third is optional and enables image analysis. The three downloads together take approximately 3.8 GB. Model weights stay outside the repository. Keep the Ollama API private.

After starting the app, open the composer model selector. The list comes from the Ollama tags endpoint. Thinking appears only when the selected model advertises that capability. Voice replies always use fast mode. Small models can make factual mistakes. The app uses a bounded decimal calculator for standalone numeric queries.

Uploaded images for the current turn are resolved from the account database, resized to at most 768 pixels on the longer side, and encoded as JPEG for a vision model. A local text model can switch to an installed local vision model for that turn. Without one, the text model receives metadata and available OCR text. CPU image inference can take minutes. For an OpenAI-compatible or Gemini connection, choose a model with image input support.

## Response effort

The composer opens at Instant. Medium and High request more detail and increase output limits on compatible local models. An account can turn off automatic effort in General. With automatic effort enabled, longer or more complex text prompts can move from Instant to Medium. Native Thinking appears only when an Ollama model reports support. These controls do not unlock additional models or hosted tools.

## Personal keys in account mode

Open **Model & API** over HTTPS or loopback. The server checks the supplied key against the provider’s model catalogue, then filters out known non-chat models. Listing a model does not ensure your project has billing, quota, image input or search access. A failed provider request reports an error. Disconnect to use the host again.

- The server binds the key to the login session digest. Pending selection expires after five minutes. A connected key expires six hours after connecting or saving changes. Sign-out, revoking another login and server restart also release the corresponding keys. Open tabs share a login. A stale tab receives a conflict and must reload to send. Requests already sent cannot be recalled.
- The provider endpoint is fixed. Keys travel in HTTPS request bodies to Oxygen and in headers to the provider. Oxygen excludes personal keys from SQLite, browser storage, settings responses, transcripts and logs. Never paste the key into a chat or a custom instruction. Only use a trusted host and a restricted, budgeted project.
- [OpenAI Responses](https://developers.openai.com/api/docs/guides/tools-web-search/) receives store=false. [Gemini](https://ai.google.dev/api/generate-content) uses streaming generation and [Google Search grounding](https://ai.google.dev/gemini-api/docs/google-search). Each provider applies its own retention and billing rules. Auto uses search intent and current-topic detection. Always requests a search on model replies. A selected browser excerpt can supply evidence directly. Search responses wait for provider citation metadata. Unsupported tools or missing citations produce an error or an explicit inability to verify.
- Optional OpenAI speech uses gpt-4o-mini-transcribe and tts-1 with the selected AI voice. Host audio remains the default. The model receives the spoken transcript. Only opt into cloud speech if you want recordings and playback text sent for separate audio processing. A selected browser voice can also depend on a remote service.
- Background jobs, call recaps, local conversions and the host’s default configuration remain independent of the interactive connection. One account server process is required. Use a reverse proxy that does not log sensitive bodies or buffer streamed responses.

## Hosted configuration

The host default and endpoints are operator-controlled. A personal key is a separate, temporary connection. Configure environment variables in the application process or secret manager. With Compose, pass overrides through the assistant service environment and recreate that service.

| Variable | Purpose |
| --- | --- |
| BOT_PROVIDER | `ollama` by default, `embedded` in the free image, or `openai` or `gemini` |
| BOT_OLLAMA_HOST, BOT_OLLAMA_PORT | Private inference server, default 127.0.0.1 and 11434 |
| BOT_MODELS | Comma-separated allowlist of exact local model tags |
| BOT_VISION_MODEL | Optional local vision fallback, default qwen3-vl:2b. Also include it in BOT_MODELS and pull the model. |
| BOT_OPENAI_API_KEY, BOT_OPENAI_MODEL, BOT_OPENAI_BASE_URL | Operator-managed OpenAI-compatible provider |
| BOT_GEMINI_API_KEY, BOT_GEMINI_MODEL | Operator-managed Gemini provider |
| BOT_SEARCH_PROVIDER, BOT_SEARCH_API_KEY | Optional brave, tavily or serper search |

With a different provider, the Render launcher skips the private llama.cpp process. External APIs receive the relevant request data and can incur usage charges. Provider health checks use the model metadata endpoint. A compatible server missing this endpoint may report unavailable. Use only trusted provider URLs. No paid providers are required for local generation.

## Research

Without a personal key, enable online research before using Web search or Deep research. [Open-Meteo](https://open-meteo.com/en/docs) looks up a named city and returns current estimates within 90 minutes. [Frankfurter](https://frankfurter.dev/) provides dated ECB reference rates for supported currency pairs within five days, allowing for weekends and holidays. Only currency codes leave the server for this lookup. Amounts are converted with decimal arithmetic. The embedded CPU runtime displays short source excerpts directly to reduce invented claims. Built-in search uses Wikipedia. News and cricket use BBC RSS. Deep research combines encyclopedia results and available OpenAlex scholarly abstracts with configured search results, deduplicates links, and passes numbered excerpts to the model. General web search requires a configured search provider. The app saves the report and source links in the conversation unless the chat is temporary. Search queries go to the respective services. A lookup verifies source metadata and retrieves excerpts, without independently fact-checking all claims in the generated answer.
