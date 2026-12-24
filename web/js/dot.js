// Dot tasks are proposals until the user confirms a time and recurrence.
(() => {
    const node = prefNode,
        button = prefButton;
    const reminder = /^(?:hey (?:tod|chattpg|dot|oxygen)[, ]+)?(?:please )?remind me\b/i;
    const minute = 60000;
    const units = { min: 1, minute: 1, hour: 60, hr: 60, day: 1440, week: 10080 };
    const localTime = (date) =>
        new Date(date.getTime() - date.getTimezoneOffset() * minute).toISOString().slice(0, 16);
    function proposal(text) {
        let message = text.replace(reminder, "").trim();
        let due,
            interval = 0;
        const frequency = message.match(
            /\bevery\s+(?:(\d{1,5})\s+)?(minutes?|mins?|hours?|hrs?|days?|weeks?)\b/i,
        );
        const span = (match) => Number(match[1] || 1) * units[match[2].toLowerCase().replace(/s$/, "")];
        if (frequency) {
            interval = span(frequency);
            message = message.replace(frequency[0], "");
        }
        const after = message.match(/\bin (\d{1,5}) (minutes?|mins?|hours?|hrs?|days?|weeks?)\b/i);
        const clock = message.match(/\b(tomorrow\s+)?at (\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b/i);
        if (after) {
            due = new Date(Date.now() + span(after) * minute);
            message = message.replace(after[0], "");
        } else if (clock && +clock[2] <= (clock[4] ? 12 : 23) && Number(clock[3] || 0) < 60) {
            const hr = clock[4] ? (+clock[2] % 12) + (clock[4].toLowerCase() === "pm" ? 12 : 0) : +clock[2];
            due = new Date();
            due.setHours(hr, Number(clock[3] || 0), 0, 0);
            if (clock[1] || due <= new Date()) due.setDate(due.getDate() + 1);
            message = message.replace(clock[0], "");
        } else if (interval) due = new Date(Date.now() + interval * minute);
        message = message
            .trim()
            .replace(/^to\s+/i, "")
            .replace(/^[,\s]+|[,\s.!]+$/g, "");
        return { message, due, interval };
    }
    function field(d, label, control) {
        control.setAttribute("aria-label", label);
        const wrap = node("label", label);
        wrap.append(control);
        d.append(wrap);
        return control;
    }
    function choice(d, title, options) {
        const control = field(d, title, node("select"));
        for (const [id, label] of options) control.add(new Option(label, id));
        return control;
    }
    const review = (text = "", fromChat = false, existing = null) => {
        const {message,due,interval} = existing
            ? {message:existing.prompt,due:new Date(existing.nextRunAt),interval:existing.intervalMinutes}
            : proposal(text);
        const proposalEpoch = threadEpoch,scheduledEpoch=window.scheduledViewGeneration?.();
        const d = prefDialog(existing ? "Edit task" : "Review task");
        d.classList.add("dot-form","scheduled-task-editor");
        const kind = choice(d, "Task", [
            ["reminder", "Reminder"],
            ["summary", "Summarize recent TOD messages"],
            ["research", "Research a topic"],
            ["monitor", "Monitor for changes"],
        ]);
        const title = existing ? field(d,"Title",node("input")) : null;
        if (existing) {
            title.maxLength=100; title.value=existing.title;
            kind.value=existing.kind==="recurring" ? "reminder" : existing.kind;
        }
        const body = field(d, "Instructions", node("textarea"));
        body.value = message;
        body.placeholder = "What should I remember?";
        body.rows = 3;
        body.maxLength = 500;
        const time = field(
            d,
            (existing ? "Next run · " : "First run · ") + Intl.DateTimeFormat().resolvedOptions().timeZone,
            node("input"),
        );
        time.type = "datetime-local";
        if (due) time.value = localTime(due);
        const repeats = choice(d, "Repeat", [
            [0, "Once"],
            [60, "Hourly"],
            [1440, "Daily"],
            [10080, "Weekly"],
            [-1, "Custom"],
        ]);
        repeats.value = [0, 60, 1440, 10080].includes(interval) ? String(interval) : "-1";
        const custom = field(d, "Minutes between runs", node("input"));
        Object.assign(custom, { type: "number", min: "1", max: "525600", value: interval || 15 });
        const note = node("p"),
            status = node("div");
        status.setAttribute("role", "status");
        const enable = button("Online research settings", () => {
            showResearchStatus();
            researchDialog.showModal();
        });
        function update() {
            const research = ["research", "monitor"].includes(kind.value);
            custom.parentElement.hidden = repeats.value !== "-1";
            enable.hidden = !research || !!profile?.onlineResearch;
            note.textContent =
                (research ? "Scheduled queries use the server’s public sources. " : "") +
                "Results appear in TOD. Sleeping servers can deliver late. Repeats use elapsed time." +
                (existing && !existing.enabled ? " This task stays paused until you resume it." : "");
        }
        kind.onchange = repeats.onchange = update;
        researchDialog.addEventListener("close", update);
        d.addEventListener("close", () => researchDialog.removeEventListener("close", update));
        const save = button(
            existing ? "Save changes" : "Schedule",
            async () => {
                if(scheduledEpoch!==window.scheduledViewGeneration?.())return;
                const prompt = body.value.trim();
                const delay = Math.ceil((Date.parse(time.value) - Date.now()) / minute);
                const repeat = Number(repeats.value === "-1" ? custom.value : repeats.value);
                if (!prompt || prompt.length > 500) return (status.textContent = "Use 1 to 500 characters.");
                const keepTime = existing && time.value === localTime(due);
                if (title && !title.value.trim()) return (status.textContent = "Enter a task title.");
                if (!keepTime && (
                    !Number.isFinite(delay) ||
                    delay < 0 ||
                    Date.parse(time.value) <= Date.now() ||
                    delay > 525600
                ))
                    return (status.textContent = "Choose a future time within one year.");
                if (repeats.value === "-1" && (!Number.isInteger(repeat) || repeat < 1 || repeat > 525600))
                    return (status.textContent = "Enter a whole number of minutes from 1 to 525600.");
                save.disabled = true;
                try {
                    const data = await prefPost("/api/tasks", {
                        action: existing ? "edit" : "add",generation:assistantGeneration,
                        ...(existing ? {id:existing.id,revision:existing.revision,nextRunAt:keepTime ? existing.nextRunAt : new Date(time.value).toISOString()} : {}),
                        title: title ? title.value.trim() : prompt.slice(0, 90),
                        prompt,
                        kind: kind.value,
                        delayMinutes: Math.max(1, delay),
                        intervalMinutes: repeat,
                    });
                    if(scheduledEpoch!==window.scheduledViewGeneration?.())return;
                    d.close();
                    renderTasks(data.tasks,scheduledEpoch);
                    void loadProfileTasks();
                    if (fromChat && proposalEpoch === threadEpoch && activeThreadId === "dot" && input.value.trim() === text) {
                        input.value = "";
                        window.clearSentDraft?.();
                        resizeComposer();
                        syncSendButton();
                    }
                    if (existing) { if (proposalEpoch === threadEpoch) showTurnStatus("Task updated."); return; }
                    const task = data.tasks
                        .filter((t) => t.prompt === prompt.replace(/\s+/g, " "))
                        .sort((a, b) => b.id - a.id)[0];
                    if (proposalEpoch === threadEpoch) showTurnStatus(task ? "Scheduled for " + displayTime(task.nextRunAt) : "Task scheduled.");
                } catch (error) {
                    if(scheduledEpoch===window.scheduledViewGeneration?.())status.textContent = error.message;
                } finally {
                    save.disabled = false;
                }
            },
            "primary",
        );
        d.append(note, enable, status, save);
        update();
        if (text && !due) status.textContent = "Choose when to run this task.";
        if (!text) body.focus();
    };
    window.scheduleDot = review;
    window.editDotTask = task => review("", false, task);
    window.isReminder = (text) => reminder.test(text);
    window.offerDotTask = (text) => {
        if (!reminder.test(text)) return false;
        review(text, true);
        return true;
    };

    // RFC 5545. A downloaded copy is independent of later changes in ChatTPG.
    window.downloadCalendar = (task) => {
        const timestamp = (date) =>
            date
                .toISOString()
                .replace(/[-:]/g, "")
                .replace(/\.\d{3}/, "");
        const escape = (text) => text.replace(/[\\;,]/g, "\\$&").replace(/\r\n?|\n/g, "\\n");
        const fold = (text) => {
            let result = "",
                length = 0;
            const encoder = new TextEncoder();
            for (const character of text) {
                const bytes = encoder.encode(character).length;
                if (length + bytes > 75) {
                    result += "\r\n ";
                    length = 1;
                }
                result += character;
                length += bytes;
            }
            return result;
        };
        const lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Oxygen//Dot//EN",
            "BEGIN:VEVENT",
            "UID:" + crypto.randomUUID() + "@oxygen.local",
            "DTSTAMP:" + timestamp(new Date()),
            "DTSTART:" + timestamp(new Date(task.nextRunAt)),
            "DURATION:PT5M",
            "SUMMARY:" + escape(task.title),
            "DESCRIPTION:" + escape(task.prompt),
        ];
        if (task.intervalMinutes) {
            const [minutes, unit] = [
                [10080, "WEEKLY"],
                [1440, "DAILY"],
                [60, "HOURLY"],
                [1, "MINUTELY"],
            ].find(([minutes]) => task.intervalMinutes % minutes === 0);
            lines.push("RRULE:FREQ=" + unit + ";INTERVAL=" + task.intervalMinutes / minutes);
        }
        lines.push(
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            "TRIGGER:PT0S",
            "DESCRIPTION:" + escape(task.title),
            "END:VALARM",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        );
        download(lines.map(fold).join("\r\n"), "text/calendar;charset=utf-8", "reminder.ics");
    };
    function download(text, type, filename) {
        const a = node("a");
        a.href = URL.createObjectURL(new Blob([text], { type }));
        a.download = filename;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    }
    function encode(text) {
        const bytes = new TextEncoder().encode(text);
        let binary = "";
        for (let i = 0; i < bytes.length; i += 8192)
            binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
        return btoa(binary);
    }
    window.emailDraft = (text = "") => {
        const d = prefDialog("Draft email");
        d.classList.add("dot-form");
        const to = field(d, "To (optional)", node("input"));
        to.type = "email";
        if (navigator.contacts?.select) {
            const status = node("span");
            d.append(
                button("Choose a contact", async () => {
                    try {
                        const [contact] = await navigator.contacts.select(["email"], { multiple: false });
                        if (contact?.email?.length) to.value = contact.email[0];
                        status.textContent = contact && !contact.email?.length ? "No email available." : "";
                    } catch (error) {
                        if (error.name !== "AbortError") status.textContent = "Contact access unavailable.";
                    }
                }),
                status,
            );
        }
        const subject = field(d, "Subject", node("input"));
        subject.maxLength = 150;
        const body = field(d, "Message", node("textarea"));
        body.rows = 8;
        body.value = text;
        d.append(
            node(
                "p",
                "Download an editable draft. Nothing is sent. To ask about an email, attach an .eml to your chat.",
            ),
            button(
                "Download .eml",
                () => {
                    if (!to.reportValidity()) return;
                    const headers = [
                        "X-Unsent: 1",
                        "MIME-Version: 1.0",
                        "Content-Type: text/plain; charset=UTF-8",
                        "Content-Transfer-Encoding: base64",
                    ];
                    if (to.value) headers.push("To: " + to.value);
                    const parts = Array.from(subject.value);
                    const words = [];
                    while (parts.length)
                        words.push("=?UTF-8?B?" + encode(parts.splice(0, 10).join("")) + "?=");
                    headers.push("Subject: " + words.join("\r\n "));
                    const file =
                        headers.join("\r\n") +
                        "\r\n\r\n" +
                        encode(body.value.replace(/\r?\n/g, "\r\n")).replace(/.{76}/g, "$&\r\n") +
                        "\r\n";
                    download(file, "message/rfc822", "draft.eml");
                },
                "primary",
            ),
        );
    };
    document.querySelector("#dot-remind").onclick = () => review();
    const tools = node("div", null, "dot-tools");
    tools.append(
        button("Schedule a task", () => review()),
        button("Draft email", () => window.emailDraft()),
    );
    profileTasks.before(tools);

    // Refresh only after a completed run, never while a user is speaking, editing or streaming.
    let lastCheck = Date.now(),
        checking = false;
    const ready = () =>
        !document.hidden &&
        activeThreadId === "dot" &&
        !activeCall &&
        !activeSendingTurn() &&
        !input.value &&
        !document.querySelector("dialog[open]") &&
        !document.querySelector("#messages textarea");
    async function refresh() {
        if (!ready() || checking) return;
        const epoch = threadEpoch,
            start = Date.now();
        checking = true;
        try {
            const { tasks } = await request("/api/tasks");
            if (!ready() || threadEpoch !== epoch) return;
            if (tasks.some((t) => Date.parse(t.lastRunAt) >= lastCheck)) {
                const data = await request("/api/history?thread=dot");
                if (!ready() || threadEpoch !== epoch) return;
                if (data.messages.at(-1)?.id !== visibleMessages.at(-1)?.id) {
                    savedCallCards = data.calls || [];
                    showHistory(data.messages);
                }
                void loadProfileTasks();
            }
            lastCheck = start;
        } catch {
            /* Retry on the next visible interval. */
        } finally {
            checking = false;
        }
    }
    setInterval(refresh, 30000);
    document.addEventListener("visibilitychange", refresh);
})();
