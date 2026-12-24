# Screen guidance and Dot

Oxygen implements a browser screen guide and a separate local desktop helper. OpenAI’s [Skydive guide](https://help.openai.com/en/articles/20001745) and [product demonstration](https://openai.com/index/meet-skydive/) describe a macOS app with system permissions. The [Dot guide](https://help.openai.com/en/articles/20001530) and [release notes](https://help.openai.com/en/articles/6825453) also describe services tied to an OpenAI account. Oxygen uses its own account, permissions, model connections and task scheduler.

## Show me

1. Open **Skydive** beside your profile, in **+**, or in **More** on mobile. With Oxygen in focus, press **Ctrl + Space**. In the gear menu you can switch to **Ctrl + Shift + J**, disable the shortcut, add guidance preferences or enable spoken replies.
2. Type “Find voice settings” and press Enter. **Show me** points to an available control. Choose **Do it** to open the settings. Other examples include “Open projects”, “Show my tasks”, “Open Model & API” and “Turn on dark mode”. Only supported Oxygen actions can run. You can dictate a request with the microphone and review it before an action or image question.
3. For something outside Oxygen, choose **Screen**, **Camera** or **Image or video**. The browser asks which tab, window or device you want to share. A browser without screen capture can use an uploaded screenshot. For video files, scrub to a specific moment and pause.
4. Ask “Find Email” to locate a visible label. The host uses English text recognition. For questions about objects, controls without text, or the next step in a workflow, connect an OpenAI or Gemini model with image support in **Model & API**. The selected model can return up to four numbered pins. Use **Enlarge → Actual size** to inspect the marked frame. Check annotations before acting.
5. Drag the header to reposition the guide. **Stop**, closing, minimizing or pressing **Escape** twice in the guide releases capture. Stop does not recall an already submitted frame. To inspect another moment from a video, choose **Choose another moment**.

The screen marker is an Oxygen guidance overlay; it is not autonomous control of an external desktop app.

## In a voice call

In a Dot call, open Options and choose a camera or a screen. Check the local preview. Oxygen sends one still frame with each spoken question while sharing is on. For a question about current news, weather or another live source, **Stop sharing** first. A shared frame switches that turn to visual guidance. The model cannot continuously watch a video or hear its soundtrack from these frames.

**Mute** pauses new spoken questions. **Stop sharing** releases the camera or screen while conversation continues. Minimizing on mobile, ending the call or leaving the page also releases the video track. If a browser or OS blocks access, use HTTPS, allow the requested permission and retry. A mobile OS may suspend the tab when you switch apps.

## Data boundaries

- A media selection stays on the device until you ask about it. Each submitted frame goes to the Oxygen server and, when connected, your selected model provider. Frame requests exclude the web search tool. API usage may cost money. Keep private windows, passwords and codes out of view.
- Oxygen processes the image in memory. The server validates JPEG size, discards metadata and does not write frames to the conversation database. Skydive keeps up to four recent text messages for the selected source in the tab. Calls retain transcript text, including recognized or described content. Provider retention rules apply independently.
- Uploads through the ordinary **Add photos & files** flow are saved attachments. This includes uploaded email files, which can contain sensitive headers and attachments even if the model only receives extracted text.
- Web guidance cannot control another application. A response from a model, screen or email cannot supply commands for the desktop helper.

## Optional local desktop helper

Use a computer with Python 3.12, Tk, a primary display and Tesseract with English data on the command path. Use a fresh virtual environment. No server or API key is required.

```sh
python -m pip install -r desktop/requirements.txt
python -m desktop.skydive
```

Open the app you want to inspect and type a visible label in the floating helper. Choose **Capture & find**. The helper briefly hides itself and captures the primary display once. Tesseract locates matching labels. Inspect the blue circles in the preview. Press Escape to clear it. To act, select a numbered **Click** button and confirm. The preview expires after 45 seconds. A second capture checks that screen dimensions, scaling and pixels around the target remain consistent before one mouse click.

Use a single display and stable windows. On macOS the local Python host may need Screen Recording and Accessibility permissions. On Windows use the same privilege level as the target app. Screen capture and mouse control may be blocked on Wayland. Recognition and coordinates can be wrong, and a window can change after verification. Avoid sensitive or irreversible actions. This helper has no browser bridge, persistent screen recording, remote command interface or automatic launch.

## Dot tasks and drafts

- In Dot, type “Remind me to water my plants in 15 minutes every day”. Review the text, local time and interval. Closing the dialog keeps the draft. Only **Schedule** creates a task. In a call, say “Remind me…” and choose **Review reminder** on the transcript line. English phrases are supported. Enter other schedules manually.
- Choose **Schedule** on the welcome screen or **Schedule a task** in the Dot profile for a one-time reminder, a recurring summary, research or monitoring. For public research, enable **Online research**. Scheduled work uses the server configuration and never borrows a personal API key. Repeats use elapsed minutes, so local times can shift across daylight saving changes.
- View the next run and pause or resume under **Activity**. **More → Scheduled** shows task history. An active Dot tab checks for updates roughly every 30 seconds when idle. Delivery may be late while the server sleeps. With temporary storage, a restart can erase scheduled work.
- Select a scheduled task and **Add to calendar** to download an independent calendar event and alert. Import the file in your calendar. Later changes in either app do not sync.
- Attach a plain-text or HTML email as an `.eml` file of up to 2 MB and ask for a summary or draft reply. Choose **Draft email** below an answer, edit the draft, then **Download .eml**. Where supported, **Choose a contact** opens the device contact picker for one email address. The draft editor works locally. Review the draft in a compatible mail app before sending. Oxygen does not provision an inbox or send email.
