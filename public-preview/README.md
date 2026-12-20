# Oxygen public design demo

Deploy **as a new Render Static Site** on GitHub branch `before-login`. Set build command
`node public-preview/build.mjs` and publish directory `public-preview-dist`. Build from the
repository root, with no environment credentials or API services. Auto deploy can stay disabled
so future branch changes do not automatically publish. Do not deploy the source tree itself.
`/` forwards inside the static site to `/oxygen-app/`. No broad catch-all rewrite.

Recommended response headers on `/*`: `Permissions-Policy: microphone=(), camera=(), geolocation=()`,
`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.
The demo page CSP blocks browser connections in addition to excluding every provider integration.

Anyone with the HTTPS URL can open it. There is no application-level expiry or login prompt.
Sign-in buttons demonstrate navigation only and never submit credentials or open an account;
composer text and photo previews stay in the current browser tab. No live chat, recording,
dictation, search, plugin connection, workspace or account data is published.

Existing private launcher, owner credential, expiry and backend files are unchanged. They are
not copied to the static site. Before replacing an older preview, verify the new static HTTP
200 and page title and confirm private API/workspace URLs are 404. A deploy acceptance is not
proof the new URL works; verify the actual deployed service first.

## Optional live public capabilities

The rules above describe the default design-only build. Passwordless public Chat and
dictation require an explicitly approved, separate bounded backend and opt-in build flags.
See [public API release notes](../public-text-backend/README.md) for exact deployment
settings, data disclosures, cutoffs, and rollback. The public page keeps the same URL.
