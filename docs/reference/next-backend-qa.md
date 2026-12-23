# Preliminary integrated local QA: backend candidate

**Scope.** Tested committed Oxygen snapshot `60da444f8b64526266785953be5628e5186d62c0` (tree `a55ac1cb20725d2d7e5208bf6d18b2bc87f10d1b`). Pending Gemini frontend and README work were not part of this snapshot. This is not final release acceptance and no product changes were made by this QA pass.

**Build.** Extracted the commit into two separate, empty directories. Used the exact lockfile-matching Firebase/esbuild dependencies from the earlier isolated install and ran the build command specified in `Dockerfile.render` against the new Firebase entry, not a previously built bundle. Both builds used guest files `bounded`, images `cloudflare-free`, search `tavily-basic`, research `brief` and synthesis `groq-snippets`. All 50 packaged files matched byte-for-byte (46 guest manifest entries). The Firebase bundle is 167,117 bytes, SHA-256 `48979f4578adac4f0e5b392030d782ef8ad8e63733476117e7dbed47975b55f2`. Host: Python 3.12.16 / Node 24.24.0; Docker was unavailable. No container image build, push or rollout.

| Evidence | Result |
|---|---|
| Python unittest discovery | 144 passed; zero failed/skipped. Includes hosted account/workspace isolation, previously established identities, QR and storage reopening, privacy, parser, mocked providers, opt-in local visitor worker boundary. |
| JS email actions | 4 passed: default/off/on fixed return settings, reset cooldown/re-enable. |
| Disposable all-feature unified startup | Passed with exact built assets, synthetic configuration and fake Firebase SDK. Guest adapter modes match; new email action return stays off by default. No production config or keys used. |
| Guest browser journeys | 28 cases passed across the first run and one isolated retry: 7 responsive sizes; 5 navigation cases; desktop/phone each for chat, mic, images, files, web search, research, plugin search and logos. |
| Auth browser journeys | 4 cases passed: existing-user workspace entry and logout at desktop/phone sizes, plus email reset and cooldown at 1280/390 px. |
| Guest HTTP fixture | Passed on loopback. |

**Timing note.** On the first combined browser run, four of five navigation cases passed. The phone/features-enabled case timed out on its first page load at the original 5-second limit, before a UI assertion. Re-running that exact case unmodified with the same limit passed. This did not reproduce a functional failure, but it was not a wholly green first browser run.

**Data boundaries.** Tests used a temporary clean home and scratch databases. Python tests had a no-external-socket guard, browser requests were fixture-intercepted or loopback, and provider calls used doubles. Real Unicode TXT and generated PDF traversed the local guest upload/parser path. Local visitor mode exercised synthetic workers, not actual model weights/inference. No production accounts, mail, live providers, credentials, Render logs, or deployment were accessed.

**Recheck after the frontend merge.** Repeat the all-flags asset build, `python -m unittest discover -s tests -v`, `node --test tests/test_email_action_return.mjs`, all `tests/browser_*.py` scripts and `python tests/guest_api_fixture.py` from the exact combined source. Browser scripts need Playwright Chromium; `OXYGEN_TEST_CHROMIUM` can point to a local binary. Some guest fixtures also build isolated feature-on/off variants. Physical devices, real provider quality/quota, actual Firebase email delivery/return and live acceptance require separate verification. This QA did not validate the deferred frontend or fully sourced logos.
