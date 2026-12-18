# Using Oxygen across devices

Reviewed 18 December 2026. Use the same [Oxygen address](https://bot-assistant-umarmukthar03.onrender.com/) in each browser. Sign in to the same Oxygen account to access saved chats while the server retains them. Installation gives the site a launcher and a separate window where the browser supports it. The server still runs the models and stores account data.

## Choose a layout

| Environment | Official reference and observed behavior | Oxygen controls and access |
| --- | --- | --- |
| Windows, macOS and Linux web | [ChatGPT web](https://chatgpt.com/) and [Chat with Work](https://help.openai.com/en/articles/20001733) describe a common composer, tools and an adjustable response level. Availability varies by account. | Open the sidebar for history and projects. Use **+** for tools and the model button for effort and API access. The Oxygen menu can restore separate Chat and Work tabs. |
| Windows desktop | [Current desktop](https://help.openai.com/en/articles/20001276) combines ChatGPT and Codex. The [Classic companion](https://help.openai.com/en/articles/9982051) uses Alt+Space. | Edge or Chrome → Apps → Install Oxygen, or the install icon. The in-app shortcuts use Ctrl. No global companion shortcut is registered. |
| macOS desktop | [Desktop downloads](https://chatgpt.com/download/) and [Mac support](https://help.openai.com/en/articles/9275200) cover the current app. [Classic](https://help.openai.com/en/articles/9295234) has an Option+Space chat bar and system capture. | Use Safari → File → Add to Dock or Chrome installation. In-app shortcut labels use ⌘. Select files with the OS picker. |
| Mobile Safari and Android web | The [Dot guide](https://help.openai.com/en/articles/20001530) lists mobile web as unsupported for ChatGPT Dots. Browser microphone access depends on HTTPS and permission. | Oxygen deliberately makes Dot available on narrow browsers too. Open the two-line menu for chats. The waveform starts a call. The composer microphone dictates an editable message. |
| iPhone and Android apps | [New phone layout](https://help.openai.com/en/articles/20001723), [iOS listing](https://apps.apple.com/us/app/chatgpt/id6448311069) and [Android listing](https://play.google.com/store/apps/details?id=com.openai.chatgpt). The redesign rolls out gradually. Home and More surround optional shortcuts. | Install through Safari → Share → Add to Home Screen on iPhone or Chrome → Add to Home screen → Install on Android. Hold a tool in More to pin it. Use **More → Model & API** for model access. |
| iPad, tablets and split view | The phone redesign currently excludes iPad. The [Classic guide](https://help.openai.com/en/articles/8142208) describes sidebar navigation. | Wide views use the sidebar, including when installed. Narrow split windows switch to bottom tabs. Touch controls expand for coarse pointers. |

## Layout measurements

These are Oxygen measurements from Chromium at default zoom with a fresh account. The official guides provide examples and feature descriptions. They do not specify a universal pixel grid or native accessibility tree. Browser zoom, safe areas, fonts, keyboard and content affect the available space.

| CSS viewport | Navigation | Empty composer | Other controls |
| --- | --- | --- | --- |
| 1440 × 900 | 279 px sidebar | 691 × 47 | Model 62 × 31, floating call panel up to 19rem wide before video |
| 1024 × 768 | 256 px sidebar | 704 × 55 | Model 72 × 35 |
| 768 × 1024 | 256 px sidebar | 451 × 55 | Collapse the rail for writing space |
| 430 × 932 | 62 px tab bar | 398 × 51 | Menu and waveform 44 × 44 |
| 390 × 844 | 62 px tab bar | 358 × 51 | Menu and waveform 44 × 44 |
| 320 × 568 | 62 px tab bar | 288 × 51 | Call, captions and transcript 44 × 44 each |

At 42rem and below the workspace uses phone controls. To enlarge the browser view, use Ctrl or ⌘ with +, − or 0, or pinch to zoom where supported. The app does not cap zoom. The composer follows the visual viewport when the keyboard opens. Use the OS reduced-motion preference or Settings → Appearance. In the focused workspace use Ctrl/⌘ + K to search, Shift + Ctrl/⌘ + S to toggle the sidebar, Shift + Ctrl/⌘ + O for a new chat and Ctrl/⌘ + U for files. OS and browser shortcuts can take priority.

## Screen assistance

[Skydive on Mac](https://help.openai.com/en/articles/20001745) is a permissioned desktop feature in the reference product. Oxygen provides [screen guidance](SKYDIVE.md) in its web and installed layouts. Use the sidebar shortcut or **Ctrl + Space** on desktop and **More → Skydive** on a phone. Browser support determines which screens and cameras can be shared. A screen capture in a mobile browser may require a screenshot first. **Enlarge** and **Actual size** help on narrow displays.

The separate desktop helper uses the primary display. It does not register global shortcuts. The site cannot instruct the desktop helper to click. For calendar reminders, export an event on any platform with an iCalendar reader. An email draft can use the native contact picker when the browser exposes it. App-specific services such as Apple Watch pairing, iOS Home and system alarm access have no Oxygen equivalent.

## Sign-in, Dot and calls

- [ChatGPT sign-in](https://chatgpt.com/auth/login) and [account help](https://help.openai.com/en/articles/7426629) cover provider-specific sign-in paths. Oxygen uses a separate email and password account. The password visibility toggle, autofill, sign-in switch and name field are functional. Use a unique password. An OpenAI subscription does not include API credit.
- [Introducing dots](https://openai.com/index/introducing-dots/) shows a personal avatar and conversation. Oxygen has its own cloud illustration and profile, with a name, avatar, instructions, activity and files. Its scheduled work is limited to supported jobs.
- [Voice](https://help.openai.com/en/articles/20001274) and [dictation](https://help.openai.com/en/articles/12168547) are separate flows. Tap **CC** to change captions during the call. Open the transcript for source links. Calls use transcription, text generation and synthesized playback. Keep the window active, especially on mobile. Browser audio policy can require another tap.
- [Web app installation](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable) depends on the browser. Oxygen supplies an install manifest, icons, launch shortcuts and an offline notice. It keeps private pages, chat and audio out of service worker caches. It has no native store binaries, OS-wide hooks, background calling entitlement or watch client.

The [release notes](https://help.openai.com/en/articles/6825453) change over time. See the [recording inventory](reference/feature-matrix.md) for the older desktop reference and the [test report](TEST_REPORT.md) for actual browser coverage.
