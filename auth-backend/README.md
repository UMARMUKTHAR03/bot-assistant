# Oxygen sign-in handoff verification (local test only)
This is a test harness, not a deployable authentication service. It binds only an ephemeral IPv4 loopback port, uses an ephemeral per-run browser key, rejects forwarded requests, captures email in-process on localhost, and only accepts disposable .test addresses and a fresh verification ticket. No Internet mail, real identities, default credentials, production data, or account migrations. The signed-out static page does not load this harness. Never tunnel or forward these test ports.

From a checkout of this branch, supply a separate clean checkout of the native Oxygen workspace at commit `65c1119127e6ffd5fb6df7837220f9b0ea87f6e2` with its project dependencies available. Do not check native workspace files into this branch. With Playwright and Chromium installed:
```sh
python -B auth-backend/verify_stage.py --repo /absolute/path/to/pinned-native-checkout
```
Optionally provide an installed browser via `--browser` and a receipt destination via `--out`. The browser checks denied unauthorized requests, verified account creation, exact existing workspace bytes after verified login, session rotation and logout, and rate limits. Existing native workspace and repositories are not modified.

A hosted auth release requires a verified email/identity provider, stable HTTPS origin shared with the native workspace, durable one-to-one identity/session mapping, secure cookies, external access controls, abuse limits, and real-device tests. This harness cannot be configured to provide any of those.
