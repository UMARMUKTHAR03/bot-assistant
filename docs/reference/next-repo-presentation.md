# GitHub presentation handoff

**Local draft, not a publication.** The README describes the candidate source verified against runtime checkpoint `60da444`. Neither the GitHub About metadata nor the hosted service was changed for this documentation task. Before the final release, verify that the deployed commit matches the reviewed source; do not advertise locally passing provider fixtures as live production results.

## Proposed About fields

- **Description:** Oxygen is a voice and research chat assistant with a hosted guest demo and an optional local workspace powered by Ollama and Whisper.
- **Website:** https://bot-assistant-umarmukthar03.onrender.com/
- **Topics:** `python`, `ai-assistant`, `voice-assistant`, `ollama`, `whisper`, `firebase-auth`, `sqlite`, `libsql`, `self-hosted`, `docker-compose`.

## Evidence and screenshots

| Deliverable | Use / acceptance |
| --- | --- |
| Existing example output | `docs/screens/weather.webp`: dated sourced answer from a disposable signed-in workspace. Reviewed visually; the README explicitly labels it as historical QA, not a guest UI or current weather claim. Existing workspace controls moved to `docs/WORKSPACE.md`; see the [original screenshot provenance](../TEST_REPORT.md). |
| New guest view and output | After frontend integration, capture the **actual** final guest composer on desktop and mobile plus a real source result or consented harmless text-file preview. Record commit, viewport/device and whether data/provider was simulated. Label an emulated viewport as such. |
| Intermediate sign-in | Capture the actual blank Oxygen sign-in screen; no account addresses, passwords, QR tickets, codes, tokens, callback URLs, provider recipient lists or private browser tabs in any image. Do not publish raw reports or unreviewed Gemini media. |
| Workspace handoff | Use an authorized disposable fixture account; show the empty landing page, no older personal conversations or user data. The existing workspace has **not** been redesigned in this phase. |
| Release | Recheck README links, final screenshots/captions and commit against the single hosted service. Then apply the reviewed About fields on GitHub with the final release. Do not add broken placeholder-image links or use screenshots as proof of device/provider acceptance. |

Source boundaries were checked against `Dockerfile.render`, `compose.yaml`, `backend/unified_runtime.py`, `backend/storage.py`, `backend/providers.py`, `backend/local_images.py`, and the guest/visitor fixtures. The same-source test notes and local-only vs hosted limitations are linked inline in the README.
