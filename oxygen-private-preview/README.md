# Oxygen before-login private Chat and Mic preview

This folder stages the private laptop flow without changing the existing static
before-login or after-login pages. It is not a production or public deployment.
The app uses the existing before-login assets with a private UI overlay.

- The preceding 15-second private version passed a physical laptop Chat and
  live-wave dictation check. This package increases the maximum to 60 seconds;
  that duration was not tried on a physical microphone. No audio was archived.
- Start only in an authorized GitHub Codespace with a **Private** forwarded port
  8790. From the repository root run `python3 -B oxygen-private-preview/launch_private.py`.
  Enter the temporary Groq key and pilot password only at the hidden prompts.
  Open the private port URL ending in `/oxygen-app/`, username `oxygen`.
- The composer sends the current message and up to three recent complete turns
  to Groq only when the visitor presses Send. New Chat clears that context.
- Dictation explains that audio goes to Groq before the first recording. The
  inline Cancel, waveform, and Stop controls replace the in-page test panel.
  Dictation auto-detects language by default; Settings can override it. Live
  text updates the editable draft, never auto-submits Chat. Cancel removes the
  current dictation and ignores late results. The 60-second limit still applies.
- No real account login, web search, file analysis, public mic or production
  hosting is enabled here. The process expires after ten minutes or Ctrl+C.
  Revoke the Groq test key after the run.
- No changes to `main`, public deployment settings or after-login workspace.

## Optional email staging on the existing temporary Render service

The default remains owner-gated guest Chat and Mic. Do not change the existing start command:
`python -B oxygen-private-preview/hosted-pilot/render_preview.py`. The same service and
expiry are required. Without staging configuration, no account can enter a workspace.
See [optional email staging](../hosted-auth-candidate/README.md).
