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
- Typed text to Groq and microphone recording/transcription require separate
  choices. Microphone preview can send up to seven bounded snapshots only after
  opting in and tapping the waveform. Stop and final send remain separate;
  transcription updates the draft, never auto-submits Chat.
- No real account login, web search, file analysis, public mic or production
  hosting is enabled here. The process expires after ten minutes or Ctrl+C.
  Revoke the Groq test key after the run.
- No changes to `main`, public deployment settings or after-login workspace.
