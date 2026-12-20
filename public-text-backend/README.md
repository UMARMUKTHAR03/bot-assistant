# Optional public Chat and Mic for the existing static Oxygen page

The public page remains at `https://oxygen-before-login-public.onrender.com/oxygen-app/`,
without a password or account. Leave the old private owner previews gated and untouched
during validation. For the narrowly scoped API, use a **separate new free Render Web Service**
named `oxygen-public-text-api`, repo branch `before-login`, start
`python -B public-text-backend/server.py`, health path `/healthz`, one free instance,
auto deploy off, no changes to production. No external dependency install. Reserve exactly
the pinned hostname used by this release; if unavailable, explicitly revise both reviewed
hostnames and rerun tests before opting in. Enable neither capability at launch until verified.

On the server only, enter a dedicated, verified **free-only** Groq project API key as the
Render secret `OXYGEN_PUBLIC_GROQ_KEY`. Never paste it in chat, repository, or static settings.
Set `OXYGEN_PUBLIC_TEXT=on` and `OXYGEN_PUBLIC_MIC_MODE=draft` only on this service. Mode
`final` omits the draft route and UI; unset disables Mic. Mic requires explicit consent
before capture/sending. Draft previews are separately user-activated, rolling six-second
excerpts with independent quotas; each full recording is capped at 60 seconds/1,920,000
bytes. Stop transcribes once into the editable composer; Dictation never presses Send.
Voice calls, accounts, workspace, saved personal data, PDFs, plugins and live search are
out of scope. Health does not imply either provider is configured or working.

On the existing new static site (not the old private sites), the same build command and
publish path apply; configure only non-secret `OXYGEN_PUBLIC_CHAT_ORIGIN=https://oxygen-public-text-api.onrender.com`
and `OXYGEN_PUBLIC_MIC_MODE=draft`. The build's CSP allows only that one browser API origin.
For Mic, allow `Permissions-Policy: microphone=(self), camera=(), geolocation=()` on the new
static site; do not use `microphone=()` for an enabled build. No provider key in static config.
A disabled build is the rollback: clear both static settings and redeploy the existing static
site, disable the API switches, and keep the old resources alone until replacement is verified.

Backend: each capability independently limits concurrency and rolling UTC-independent
minute/hour/day requests; these extra process-local caps reset after restart and may be
shared across visitors behind one Render ingress address. The app won't trust arbitrary
forwarding headers for quota identity. A direct HTTP client can imitate Origin; it is not
authentication. Use the free-only provider project and disable the endpoint if unexpected
traffic occurs. No server-side chat/audio persistence, content logging, account/history access,
or prompt bodies in error output. Browser draft and conversation stay in that tab except
for explicitly sent text/recent context and consented audio sent to Groq. Groq's separate
data handling terms apply. Network/provider/browser results must be verified from the actual
public link after approvals; don't equate synthetic tests with device or provider success.

References: [Render DDoS and ingress](https://render.com/articles/how-render-handles-ddos-attacks),
[Groq rate limits](https://console.groq.com/docs/rate-limits) and [Groq API](https://console.groq.com/docs/api-reference).
