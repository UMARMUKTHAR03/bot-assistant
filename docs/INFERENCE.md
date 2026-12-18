# Model and research operations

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

## Hosted configuration

Account mode ignores provider endpoints and credentials submitted by clients. Configure environment variables in the application process or secret manager. With Compose, pass overrides through the assistant service environment and recreate that service.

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

Enable online research before using Web search or Deep research. Built-in search uses Wikipedia. News and cricket use BBC RSS. Deep research combines encyclopedia results and available OpenAlex scholarly abstracts with configured search results, deduplicates links, and passes numbered excerpts to the model. General web search requires a configured search provider. The app saves the report and source links in the conversation unless the chat is temporary. Search queries go to the respective services. A lookup verifies source metadata and retrieves excerpts, without independently fact-checking all claims in the generated answer.
