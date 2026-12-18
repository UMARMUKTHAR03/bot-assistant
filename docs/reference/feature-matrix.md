# Reference and feature audit

The reference images stay local. Rows identify representative moments, not exact transition boundaries. The comparisons normalize viewport dimensions and keep live content differences. A captured screen verifies rendering only. See [verification](../TEST_REPORT.md) for interaction tests.

| Time | Feature | Frontend | Endpoint | Storage | Evidence | Scope |
| --- | --- | --- | --- | --- | --- | --- |
| 0:04 | New chat, Chat and Work | shell.js | /api/conversations | conversations | home-1366.png | Unified by default, separate Chat and Work tabs available |
| 0:20 | Coding workspace | space.js | /api/workspace | code_tasks | coding.png | Local Git repositories and isolated JS tests |
| 1:03 | Add photos and files | shell.js | /api/attachments | attachment_blobs | tools.png | Image generation requires provider credentials |
| 1:40 | Rename, pin, share and archive | chat.js | /api/conversations | conversations | conversation-menu.png | Export and system share |
| 2:10 | Work | shell.js | /api/chat | messages | work.png | Chat, files and task history, limited automation |
| 2:20 | Temporary chat | chat.js | /api/chat | none | temporary.png | In-tab until saved explicitly, text only |
| 2:40 | Dot | call.js | /api/profile | assistant_profile | dot.png | Private history excluded |
| 3:00 | Browser and takeover | browser.js | /api/browser | in memory | browser.png | Selected public HTTPS domains in account mode |
| 3:30 | Activity and profile | profile.js | /api/profile | assistant_activity | profile.png | Activity is based on new account data |
| 3:45 | Customize | profile.js | /api/profile | assistant_profile | customize.png | Subset of reference controls |
| 5:13 | Character picker | profile.js | /api/profile | assistant_avatar | avatar.png | Preset and custom image |
| 5:40 | Messages | chat.js | /api/chat | messages | chat.png | Responses vary by provider |
| 6:00 | Space and files | space.js | /api/workspace | generated_files | space.png | Empty until files are added |
| 6:20 | Sheets | space.js | /api/workspace | space_meta | sheet.png | CSV-based editing and XLSX export |
| 6:40 | Plugins and skills | profile.js | /api/settings | assistant_config | plugins.png | Read-only token connections require user authorization |
| 7:30 | General settings | profile.js | /api/settings | assistant_config | settings.png | Subset of account controls |
| 8:10 | Appearance | profile.js | /api/settings | assistant_config | appearance.png | Theme, contrast, accent, foreground and background |
| 8:20 | Voice | mic.js | /api/mic | assistant_config | voice.png | Installed voices depend on device |
| 9:20 | Account and logout | profile.js | /auth/logout | sessions | account.png | Local identity, no subscription or billing |
| 9:50 | Dictation | mic.js | /api/transcribe | none | dictate.png | Synthesized microphone input |
| 10:10 | Voice call | call.js | /api/chat | messages | mobile-call.png | Mobile adaptation of desktop reference |
| 10:40 | Call transcript | call.js | /api/calls | messages | transcript.png | Captured on desktop after mobile call |
| 11:05 | Call ended | call.js | /api/call-end | call_ends | completed.png | Interrupted speech stored separately |
