# Optional Oxygen email staging

This package mounts on the existing owner-only temporary preview. **Disabled by default**:
the default guest chooser is a demo; no provider request, signed-in workspace or new deployment
is enabled by including these sources. No native account or chat history is imported.
Only verified email/password accounts in the isolated staging project are supported.
Google/Apple/Microsoft/phone/QR are not connected.

## Build and configure (existing service only)
- Keep the existing service, branch, start command, owner gate and expiry. No production changes.
  Include `python -m pip install -r hosted-auth-candidate/requirements-candidate.txt` in the
  Render build, preserving any existing build steps. The pinned browser SDK and its legal
  notice are included; no external runtime scripts or Node installation at launch.
- For an intentional SDK rebuild only: from this directory use `npm ci --ignore-scripts`,
  then `npm run build`. The package lock pins actual dependency integrity digests.
- Use a dedicated free Firebase Spark staging project, enable Email/Password, email
  enumeration protection, a free default Firestore database with **no direct client
  access** to the profile collection, and appropriate user registration restrictions
  and quotas. Do not use a production service account or billing upgrade. The owner
  gate does not restrict access to Firebase's public client APIs. Scope server IAM
  to session verification/revocation and this isolated profile store.
- Add only the authorized preview host as necessary. Restrict public client config
  to intended web origins/APIs. Supply the service credential through a Render secret
  file at `/etc/secrets/oxygen-firebase-stage.json`, never as code or browser input.
- Set `OXYGEN_STAGING_AUTH=firebase-email`, `OXYGEN_STAGING_PROFILES=firestore`,
  `OXYGEN_AUTH_ORIGIN=https://oxygen-chat-mic-private-preview.onrender.com`,
  `OXYGEN_FIREBASE_CREDENTIAL_FILE=/etc/secrets/oxygen-firebase-stage.json`,
  matching `OXYGEN_FIREBASE_PROJECT_ID` and `OXYGEN_APPROVED_PROFILE_PROJECT`,
  `OXYGEN_FIREBASE_WEB_API_KEY`, and `OXYGEN_FIREBASE_WEB_APP_ID`. Exact Render host,
  HTTPS, existing pilot owner password/key, unexpired preview and no emulator overrides
  are required. Setup failure does not authorize workspace access. Do not silently
  extend the expiry or create a new service.
- Validate verification, resend, password reset, sign-in and logout using a designated
  disposable inbox after the project is configured. No real email/device result is
  implied by successful offline tests.

## Boundaries
Email verification is required before a session is issued. In the staging database only
the provider UID, display name and onboarding-complete state are retained; no birthday,
password or personal workspace records. Logging out revokes that UID's staging sessions.
A returning account sees the pinned native layout and its own footer name only. The
post-login app's private APIs and legacy scripts do not run in this read-only shell.
The staged snapshot includes the native MIT license and per-asset provenance.
