"""User-launched local screen helper. No web bridge, network access or stored screenshots."""

from io import BytesIO
from time import monotonic

from PIL import Image, ImageGrab
from backend.screen_text import text_guide, words


def locate(snapshot, question):
    image = snapshot.copy()
    image.thumbnail((2880, 1800))
    stream = BytesIO()
    image.convert("RGB").save(stream, format="PNG")
    return text_guide(words(stream.getvalue(), *image.size), question)["points"]


def checked_position(before, after, display, point):
    """Refuse changed targets or inconsistent display scaling, including after resize."""
    if before.size != after.size:
        raise ValueError("Display size changed. Capture again.")
    width, height = before.size
    dw, dh = display
    if abs(width / dw - height / dh) > 0.01:
        raise ValueError("Unexpected display scaling. Use one primary display.")
    x, y = point["x"] / 100, point["y"] / 100
    if not (0 < x < 1 and 0 < y < 1):
        raise ValueError("The target is outside the screen.")
    px, py = round(x * width), round(y * height)
    region = (max(0, px - 100), max(0, py - 48), min(width, px + 100), min(height, py + 48))
    if before.crop(region).convert("RGB").tobytes() != after.crop(region).convert("RGB").tobytes():
        raise ValueError("This area changed. Capture again and check the target.")
    return min(dw - 1, round(x * dw)), min(dh - 1, round(y * dh))


def main():
    import tkinter as tk
    from tkinter import messagebox, ttk
    from PIL import ImageTk

    root = tk.Tk()
    root.title("Skydive · Oxygen")
    root.attributes("-topmost", True)
    box = ttk.Frame(root, padding=14)
    box.pack(fill="both", expand=True)
    ttk.Label(box, text="Find a visible label", font=("Helvetica", 15, "bold")).pack(anchor="w")
    row = ttk.Frame(box)
    row.pack(fill="x", pady=8)
    query = ttk.Entry(row, width=30)
    query.pack(side="left", fill="x", expand=True)
    query.focus()
    status = tk.StringVar(value="Your primary screen stays on this device. Esc clears the preview.")
    ttk.Label(box, textvariable=status, wraplength=460).pack(anchor="w")
    canvas = tk.Canvas(box, highlightthickness=0, bg="#141416")
    controls = ttk.Frame(box)
    controls.pack(side="bottom", fill="x")
    snapshot = None
    captured = 0
    pending = None

    def clear(message="Preview cleared."):
        nonlocal snapshot, pending
        if pending:
            root.after_cancel(pending)
            pending = None
        snapshot = None
        canvas.delete("all")
        canvas.photo = None
        canvas.pack_forget()
        for widget in controls.winfo_children():
            widget.destroy()
        status.set(message)
        root.deiconify()
        query.focus()

    def execute(point):
        nonlocal pending
        pending = None
        try:
            if not snapshot or monotonic() - captured > 45:
                raise ValueError("Preview expired. Capture again.")
            import pyautogui

            position = checked_position(snapshot, ImageGrab.grab(), pyautogui.size(), point)
            pyautogui.click(*position)
            clear("Clicked once. Capture again for another step.")
        except ValueError as exc:
            clear(str(exc))
        except Exception:
            clear("Click unavailable. Check Accessibility permissions and the optional dependencies.")

    def approve(number, point):
        nonlocal pending
        if messagebox.askokcancel(
            "Click once?",
            f"Click marker {number} · {point['label']}?\n"
            "Review the exact location. Cancel if it could send, delete or purchase anything.",
            default="cancel",
            parent=root,
        ):
            root.withdraw()
            pending = root.after(450, lambda: execute(point))

    def capture():
        nonlocal snapshot, captured, pending
        pending = None
        try:
            snapshot = ImageGrab.grab()
            captured = monotonic()
            points = locate(snapshot, query.get().strip())
            if not points:
                clear("No matching label. Try fewer words or enlarge the text.")
                return
            preview = snapshot.copy()
            preview.thumbnail(
                (
                    min(920, int(root.winfo_screenwidth() * 0.8)),
                    min(630, int(root.winfo_screenheight() * 0.60)),
                ),
                Image.Resampling.LANCZOS,
            )
            canvas.configure(width=preview.width, height=preview.height)
            canvas.photo = ImageTk.PhotoImage(preview)
            canvas.create_image(0, 0, anchor="nw", image=canvas.photo)
            canvas.pack(pady=12)
            for n, point in enumerate(points, 1):
                x, y = point["x"] * preview.width / 100, point["y"] * preview.height / 100
                canvas.create_oval(x - 13, y - 13, x + 13, y + 13, outline="#0878fa", width=3)
                canvas.create_text(
                    x,
                    y + 22 if y < 26 else y - 22,
                    text=str(n),
                    fill="#0878fa",
                    font=("Helvetica", 13, "bold"),
                )
                ttk.Button(controls, text=f"Click {n}", command=lambda i=n, p=point: approve(i, p)).pack(
                    side="left"
                )
            ttk.Button(controls, text="Clear", command=clear).pack(side="right")
            status.set("Check each blue circle before choosing a click. Preview expires in 45 seconds.")
            pending = root.after(max(1, int((captured + 45 - monotonic()) * 1000)), clear)
            root.deiconify()
        except Exception:
            clear("Capture failed. Check screen recording permission and Tesseract on PATH.")

    def start(event=None):
        nonlocal pending
        clear("")
        if not query.get().strip():
            status.set("Type a label, such as Settings.")
            return
        root.withdraw()
        pending = root.after(1100, capture)

    ttk.Button(row, text="Capture & find", command=start).pack(side="right", padx=5)
    query.bind("<Return>", start)
    root.bind("<Escape>", lambda e: clear())
    root.mainloop()


if __name__ == "__main__":
    main()
