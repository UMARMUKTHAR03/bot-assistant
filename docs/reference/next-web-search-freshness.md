# Guest Web Search: Task 7 freshness checkpoint

The live walkthrough established that Web Search displayed results and that one
Benzinga link opened. It did not establish that a particular article was the
latest, nor that the link belonged to the later SpaceX query.

For explicit recent-news wording, Oxygen now sends the original query once to
Tavily Basic Search with news topic and dated results filtering. “SpaceX latest
news” and “OpenAI latest news” use a rolling seven-day window. “SpaceX news
today” and “இன்றைய செய்திகள்” use 24 hours. Normal questions (including product
versions), recognized historical/date-specific wording and quoted searches keep
their original basic payload. This lightweight intent check is not universal
language understanding and doesn't guarantee that a news article is relevant.

Only the provider's structured date field is parsed, never snippets, URLs, or the
time the query was submitted. The date shown is Tavily's estimate of publication
or update, normalized to a UTC date when a timestamp has a timezone. The server
drops missing/invalid/future/out-of-window dates for requested news windows. A
date without a time is omitted on the ambiguous cutoff day. Results retain the
provider's ranking. Empty results do not trigger a second query or silent window
expansion. Opening the source is still necessary to verify its date and claims.

The change retains basic depth, auto-parameters off, five results maximum and no
answers, images, extraction or extra provider calls. The search depth determines
the charge: one credit per basic request. It does not enable paid overage or
change Oxygen's quotas. See [Tavily Search API](https://docs.tavily.com/documentation/api-reference/endpoint/search)
and [Tavily Credits](https://docs.tavily.com/documentation/api-credits).

Offline acceptance: `tests/test_guest_search.py` checks request contracts, date
and cutoff handling, costs/one-call behavior, isolation and HTTP limits.
`tests/browser_guest_search.py` checks example queries, the window, source date
label and links, honest empty states, cancellation and retries on desktop and
phone-sized Chromium viewports. These tests use injected transport/browser
fixtures, not a provider or physical phone. The quality of live headlines remains
an acceptance check; the code makes no claim that ranking or facts were verified.
