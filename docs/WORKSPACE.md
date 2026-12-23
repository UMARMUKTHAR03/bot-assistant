# Using the signed-in Oxygen workspace

These instructions describe the account workspace, **not** the public guest screen. Capability depends on the chosen local or hosted runtime. The existing images are from [fixture-account QA](TEST_REPORT.md), not proof of the current hosted interface.

## Skydive and Dot

Open **Skydive** beside your profile, in the composer **+** menu or in **More** on a phone. Press **Ctrl + Space** to open it from the keyboard. Try “Find voice settings”, then choose **Do it**. Share a screenshot, camera, screen or paused video frame to locate a visible label. Connect a vision model for scene analysis.

![Skydive locating an email field on a sample screenshot](screens/skydive.webp)

- **Dot tasks** turn “Remind me to stretch in 15 minutes every day” into a [schedule you can review](screens/review-task.webp). Schedule summaries and public research, check activity or export a calendar event.
- **Email** accepts an uploaded `.eml` message for analysis. Choose **Draft email** under a reply to edit it and download a draft. You choose when to send from your email client.
- **Desktop helper** can find a visible label locally and click it once after confirmation. It runs separately from the website.

Read the [guide to setup, screen capture and data sharing](SKYDIVE.md).

## Connect your model (local installation only)

The hosted public site does **not** accept personal model API keys or manual connector access tokens. It uses the operator-configured service. The steps below apply to a trusted loopback self-hosted installation, including Compose. See [local visitor modes](LOCAL_RUNTIME.md).

1. Sign in to your local Oxygen workspace with an Oxygen account. Open **Settings → General → Model & API**. You can also use **More → Model & API** on a phone or the model menu in the composer.
2. Select **OpenAI** or **Google Gemini**. Paste a restricted API key in the password field and choose **Get models**. Choose a model returned for the key. Availability depends on the provider and project.
3. Choose **Auto** for detected current questions, **Always** for web research on each model reply, or **Off**. OpenAI users can opt into paid transcription and an AI-generated voice. Select **Connect**. Check the model name in the composer before sending.
4. **Disconnect** restores the host model. The server holds a connected key in memory for this login for up to six hours after connecting or updating it. Logout and server restarts remove it. Use a trusted host, set provider limits and keep keys out of messages and Git.

Model calls can send conversation context, selected memory, instructions and attachments to the provider. Charges for API models, web tools and speech are separate from consumer subscriptions. See [provider data handling](INFERENCE.md).

### Check current information

Ask “What’s the weather in Chennai?” or “Convert 100 USD to INR”. Without a personal key, enable **Online research** first. The built-in tools can retrieve weather estimates, dated exchange rates, BBC headlines, Wikipedia summaries and scholarly results. For broader coverage, choose a search-capable API model or configure a search service. Check source links, timestamps and location before relying on an answer.

[Dot welcome](screens/dot.webp) · [API setup](screens/api.webp) · [Sourced weather response](screens/weather.webp) · [Voice transcript with source](screens/call-sources.webp) · [Sign-in and registration](screens/registration.webp)

## Get around

| Desktop | Phone |
| --- | --- |
| Use the sidebar to open a new chat, Dot, Space or Plugins. Choose **More → Customize sidebar** to add shortcuts. | Open the two-line menu for history. Use **Home**, **Dot** and **More** at the bottom of the screen. |
| Press **Ctrl / ⌘ + K** to search actions, chat titles and message text. Use **Ctrl / ⌘ + Shift + S** to collapse the sidebar. | Hold a tool in **More** to pin it. Keep up to two extra tabs. Hold a pinned tab to replace or unpin it. |
| Select **Instant** beside the microphone to adjust response effort. The **Oxygen** menu can restore the separate **Chat** and **Work** tabs. | Tap **Ask anything** to expand the composer and reveal effort, voice and temporary chat controls. |

| Phone home | More tools | Voice call |
| --- | --- | --- |
| ![Home](screens/mobile.webp) | ![Tools and search](screens/more.webp) | ![Full-screen voice call](screens/mobile-call.webp) |

## Talk to Dot

1. Open Oxygen on HTTPS or localhost. Choose the **waveform** to start a voice chat, or select **Dot → Call**. Give your browser microphone access.
2. Speak when **Listening** appears. After a pause, Oxygen transcribes your speech, streams a reply and plays it aloud. **Settings → Voice** controls language, input and output devices, pause duration and optional interruption by speaking. Headphones help prevent feedback.
3. Use **Mute** to release microphone input or **Interrupt** to stop a reply. Drag the desktop call card by its header, or minimize and restore it on a phone.
4. The video button shares a camera or screen when supported. Each spoken question sends one frame to Oxygen and any connected vision provider. Avoid sensitive screens. **Stop sharing** returns to ordinary conversation and web research.
5. Toggle **CC** for captions. Open **Call transcript** for live text and source links. **End Call** saves a call card in the conversation. Reopen it to read or download the transcript. Switching to another chat ends the call.

If Dot mishears a name or place, check the transcript and repeat the question with a clear city name. For English with the embedded workspace speech decoder, select **Settings → Voice → Speech language → English** to enable an English vocabulary hint. Verify locations against the linked source.

The **microphone** beside the composer is for dictation. Confirm a recording to insert text, check the words, then send it. Calls require a saved chat because they keep a transcript.

![Desktop call card and transcript from a simulated microphone test](screens/transcript.webp)

## Work with messages and files

- **Chat** streams answers and supports stop, retry, editing, prompt versions, read-aloud, feedback, sharing and archiving. Votes stay in your own account.
- **Temporary chat** ignores saved memories and instructions by default. Choose **Personalized** to use them for the current chat. **Save chat** copies completed text exchanges into history. Attachments and source cards stay out of that copy. External providers apply their own data policies.
- **Projects** group conversations. The plus menu opens file upload, Space, sketching, research, project selection and scheduled work. **Work history** tracks recent tasks on this device.
- **Space** organizes uploaded and generated files, including PDFs, Office documents, slides and spreadsheets. **Coding workspace** supports local project files, Git diffs and sandboxed JavaScript checks.
- **Settings** includes appearance, instructions, memory, voice, usage, storage, privacy and account security. The usage chart counts user messages over seven UTC days.

<details>
<summary>Explore the workspace screenshots</summary>

| Tools | Separate Work layout |
| --- | --- |
| ![Composer tools](screens/tools.webp) | ![Work](screens/work.webp) |
| **Space** | **Plugins** |
| ![Space files](screens/space.webp) | ![Plugin directory](screens/plugins.webp) |
| **Settings** | **Usage** |
| ![Settings](screens/settings.webp) | ![Activity chart](screens/usage.webp) |

[Voice settings](screens/voice.webp) · [Mobile settings](screens/mobile-settings.webp) · [Search](screens/search.webp)

</details>
