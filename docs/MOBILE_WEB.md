# Mobile web experience

Oxygen is an independent responsive web application. Its design borrows familiar mobile interaction patterns without claiming to be the original ChatGPT native app or to provide its private services.

| Surface | Supported web behavior |
|---|---|
| Home and More | Compact tabs and tool grid; real saved favorites, Search, Settings and Customize entry. |
| Chat actions | New chat, existing private share, pin/project/lock/archive/delete, find within visible conversation and attached-file list. |
| Space | Owner-scoped file filters and favorites; locked/deleted files are not exposed. Permanent deletion, expiry and workspace reset remove favorite metadata. |
| Scheduled and Activity | Actual task creation, status/search filters, access to task history, activity ordering, persisted preferred startup workspace. |
| Dictation and attachments | Explicit microphone start/stop/cancel, editable draft; Camera/Photos/Files pickers where supported, late picker results bound to the originating conversation. |
| Chat Voice | Separate orb presentation with the real voice pipeline, listening/speaking/connection state, mute, exit and transcript. |
| Dot call | Telephone-style mobile call, timer, audio, mute/end, minimized bar, and recap when available. |
| Settings | Responsive settings groups, separate actual browser voice selection for Chat/Dot, account-scoped nickname and startup preferences. Provider fallback is clearly described. |

Browser permission and available devices determine microphone, camera, screen and speaker capabilities. Choosing a camera file does not automatically send or upload it. Browsers handle system audio output; website code cannot guarantee native speaker routing, haptics, raise-to-ear gestures or background microphone operation. Native OS-level automation requires a separate native desktop/mobile integration and is not claimed for the hosted page.

## Verification

Run the browser suites from the repository root with the dependencies and Chromium installed as documented in the README:

```sh
python -m tests.browser_native_navigation
python -m tests.browser_native_profile
python -m tests.browser_native_voice
```

Fixtures use disposable accounts and synthetic model/audio inputs. Physical mobile camera/microphone permissions, provider response and cross-device authentication require separate acceptance checks. Keep confidential recordings, access credentials and personal chats out of source control and screenshots.

See the [actual web screenshot gallery](screens/README.md), [workspace guide](WORKSPACE.md) and [known limitations](KNOWN_LIMITATIONS.md).
