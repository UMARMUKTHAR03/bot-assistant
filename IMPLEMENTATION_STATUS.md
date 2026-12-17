# Implementation status

The development branch is feature/hosted-dot. Account mode, isolated storage, model routing, browser controls, file operations, scheduling and voice are integrated. The migration test used disposable copies. The original uploaded data remains separate from registration.

See TEST_REPORT.md for what was exercised and KNOWN_LIMITATIONS.md for gaps. Use git diff --stat 4910f02..HEAD for the complete change list. The GitHub connector now has access to the feature branch. The free Render configuration uses temporary storage.

Check the remote SHA and CI for each release. Use a persistent host with authorized storage and inference. Verify TLS, origin checks, model, voice and restart recovery before accepting public users.

## Hosted voice revision

The free deployment now includes quantized Whisper Tiny. The desktop call card can be repositioned. Mobile controls include a responsive avatar, full-screen call and restore bar. The public voice turn, dictation and transcript checks are in [the test report](TEST_REPORT.md). See [the README gallery](README.md) for outputs and [architecture](ARCHITECTURE.md) for request flow.

The desktop reference was scanned for changes across 20,120 frames. Its 640 px crop shows a roughly 124 px sidebar and 307 px composer. The desktop layout uses 19.4% and 48% of viewport width with bounds. The compact call card measures 256 by about 100 CSS pixels at 1366 px while listening. Additional controls appear during generation. Mobile is an adaptation. Provider labels, account-specific content and some menus differ from the recording.
