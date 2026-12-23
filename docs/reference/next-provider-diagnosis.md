# Guest Images, Search and Research: pre-release checkpoint

**Scope:** Oxygen guest routes on the recovered release baseline. This is an offline
compatibility and error-reporting checkpoint, not verification of a production
provider request. No production settings, credentials, logs, quotas or accounts
were inspected/changed. No generation, search credits, billing, push or deployment.

## What failed, and what the evidence establishes

- **Research.** Both reported runs displayed a generic error, including the run
  without synthesis. In the deployed-source baseline browser, a successful HTTP
  200 brief containing a valid 500-code-point excerpt with a supplementary Unicode
  character shows the exact generic error. Python counted code points while the
  JavaScript validator counted UTF-16 units. The new validator agrees with the
  backend and renders the same numbered evidence; a missing/invalid optional
  interpretation does not suppress sources. The real question's response was
  not observed, so this is not a claim about its exact content or failure cause.
- **Images.** Model and call match Cloudflare's documented FLUX.1 schnell
  endpoint, four steps and Base64 image output. The adapter previously rejected
  a valid result-only HTTP 200 REST envelope if it lacked a success flag. A
  synthetic PNG now passes with or without an explicit true flag and is
  independently decoded, bounded and re-encoded; explicit failures and nonempty
  errors are rejected. A generic failure on the first live prompt alone does not
  identify the HTTP status, credentials, moderation, capacity or response shape.
- **Same-origin POSTs.** For same-origin mode, Fetch specifies a null Origin
  with no-referrer for POST; deployed-browser behavior varies. A Chromium 158
  loopback check sent the correct Origin even before the change, so it did **not**
  reproduce a live failure. Guest Files/Images/Search/Research now set same-origin
  policy with explicit root-only referrer, omit credentials and forbid redirects.
  Strict server Origin validation is unchanged. Physical phone testing is outstanding.
- **Quotas.** Local searches and briefs share 3 attempts/minute globally,
  4/hour per peer-network bucket, 16/day globally, one in flight. Each brief can
  use up to two Tavily Basic requests; when the second cannot run, first-pass
  evidence is returned as partial. Local images allow 2/minute globally,
  3/hour per peer-network bucket, 8/day globally, one in flight. Limits reserve
  capacity before upstream work; failures can consume the attempt budget. The
  first two web searches alone do not prove why research failed. The old UI
  handled ordinary HTTP 429 separately from the generic research failure. An
  initial image countdown of more than 60 seconds is consistent with a local
  window: the old code substituted 60 seconds for any provider 429 and 30 for
  concurrency. It does not establish exhaustion of Cloudflare's own credits.
- **Reporting.** Standard, allowlisted reason codes distinguish local window or
  concurrency limits, provider throttling/quota/busy, timeout and unavailability.
  No provider error bodies are sent to visitors. Retry-After is relayed only as
  a valid bounded delay; no countdown is invented for unknown resets. Cloudflare
  429 can represent allocation *or* capacity. Tavily 429, 432/433, 434, and
  transport/upstream timeouts have distinct classifications. No quotas were raised.
- **Build/runtime.** The image model, Tavily route, and optional synthesis have
  build markers checked against runtime flags at startup. Search and Research
  use the same search adapter; no Tavily Research API, additional billing, or
  mandatory Groq call is needed for the base brief. Successful web results do
  not establish whether a later run succeeded or had room in the shared limit.

## Evidence / next acceptance

- Offline: `python -m unittest discover -s tests -p 'test_guest*.py' -q`.
  MockTransport contract, direct localhost GuestAPI status/quota/partial tests,
  bounded outputs and sanitized failures. The same valid Unicode fixture was
  separately checked against the pre-fix build: baseline showed the exact error
  (“Research unavailable. You can run it again.”); the patched build rendered it.
- Built Chromium journeys: `tests/browser_guest_images.py`,
  `tests/browser_guest_search.py`, `tests/browser_guest_research.py`; set
  `OXYGEN_TEST_CHROMIUM` to the installed browser executable. Each exercises
  1366×850 and 390×844 viewports with deterministic local fixtures; these are not
  physical-device or provider tests.
- At the agreed hosted acceptance stage after cooldown, use one harmless image
  prompt and one base brief with optional synthesis off. Check an actual image
  displays/downloads and numbered evidence opens; then optionally validate
  consented synthesis. If a request fails, capture *only* its Oxygen HTTP status,
  public X-Oxygen-Reason and bounded Retry-After (if present), not request bodies,
  headers containing credentials, provider logs, or user data. Don't keep retrying,
  widen limits or enable paid services. Validate actual mobile separately.

References: [Cloudflare model](https://developers.cloudflare.com/workers-ai/models/flux-1-schnell/),
[Run-model REST response](https://developers.cloudflare.com/api/ai/methods/run-model/),
[Cloudflare error codes](https://developers.cloudflare.com/workers-ai/platform/errors/),
[Tavily Search](https://docs.tavily.com/documentation/api-reference/endpoint/search),
[Groq chat](https://console.groq.com/docs/text-chat),
[Fetch: Origin header](https://fetch.spec.whatwg.org/#append-a-request-origin-header).
