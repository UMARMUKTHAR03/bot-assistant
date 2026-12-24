# Oxygen screenshot gallery

Seven carefully selected current Oxygen fixture captures. All are rendered web UI, not native apps, live provider results, or actual private accounts. Guest and auth screens use built assets and synthetic/disabled providers; signed-in screens use disposable accounts, a deterministic model and synthetic microphone. No passwords, real QR credentials or personal conversations are included.

| File | Viewport |
| --- | --- |
| `release-desktop-home.webp` | 1363×936 guest |
| `release-phone-login.webp` | 390×844 intermediate auth |
| `native-desktop-home.webp`, `native-desktop-tools.webp`, `native-desktop-output.webp` | 1363×936 workspace |
| `native-phone-home.webp`, `native-phone-call.webp` | 390×844 mobile-sized workspace |

Signed-in images are regenerated with `python -m scripts.readme_screens` from the repository root after installing requirements and Chromium via Playwright. The harness starts a loopback-only test server, synthetic media and disposable account stores. Set `OXYGEN_TEST_CHROMIUM` to an existing Chromium binary when needed. Guest and authentication images are captured by built guest/auth fixture checks.

Earlier extensive galleries remain available in Git history; avoid republishing obsolete screenshots or private diagnostic evidence.
