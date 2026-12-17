# Implementation status

The development branch is feature/hosted-dot. Account mode, isolated storage, model routing, browser controls, file operations, scheduling and voice are integrated. The migration test used disposable copies. The original uploaded data remains separate from registration.

See TEST_REPORT.md for what was exercised and KNOWN_LIMITATIONS.md for gaps. Use git diff --stat 4910f02..HEAD for the complete change list. The GitHub connector now has access to the feature branch. The free Render configuration uses temporary storage.

Check the remote SHA and CI for each release. Use a persistent host with authorized storage and inference. Verify TLS, origin checks, model, voice and restart recovery before accepting public users.
