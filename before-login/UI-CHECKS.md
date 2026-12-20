# Before-login UI inventory

This is the signed-out UI preview and a replayable, on-device UI verification page. It does not collect real credentials, submit chats to a model, or perform live search and plugin connections.

| Area | Included in the preview |
|---|---|
| Home and responsive layout | Oxygen marks, desktop/mobile composer, accessible focus, mobile portrait layout and sidebar. |
| Sidebar and compact rail | Collapse/reopen, shortcuts, home navigation, mobile Search sign-in gate and Settings/Back. |
| Composer | Plus menu with photo picker, removable image preview, web-search toggle, and sign-in gates for tools. |
| Dialogs and navigation | Demo Login/Sign-up buttons and chooser, Close/Escape and return focus, sample Images, Deep research, Help, Plans and footer panels. |
| Plugins | Visible catalog cards, categories, details, local filtering and back navigation; Connect opens the demo gate. Recovered snapshot has 1,316 records, not the later larger test catalog. |
| Settings | Appearance, interface language and reset, dictation-language preference, clear guest chat, Privacy/Back. |
| Conversation controls | Preview responses and copy/share controls are simulations; live Chat, Search, Mic and auth are outside this snapshot. |

Serve this directory over HTTP(S) and open `phone-check.html` in a portrait phone browser. The same-origin test page loads `index.html` and checks Home, Login, Close/focus, sidebar Search, and Settings/Back. The `OXY1` result code stays in the browser until copied. These checks do not verify the accuracy of generated answers or any real account operation.

## Historical checkpoint

The separate before-login Plugins run verified 21 categories and reported 6,028 listings, including 500 signed-out Other entries. Its exact catalog source is not included here. This branch preserves the recovered 1,316-record snapshot and its demo Connect → Login → Close/Back behavior; no live account connection is claimed. No Mic work is added by this checkpoint.
