"""Local screen text recognition, shared with the offline desktop companion."""

import os
import re
import subprocess
from threading import BoundedSemaphore

OCR = BoundedSemaphore(1)


class RecognitionError(RuntimeError):
    pass


def words(raw, width, height):
    if not OCR.acquire(timeout=3):
        raise RecognitionError("The screen reader is busy. Try again in a moment.")
    try:
        data = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "11", "tsv"],
            input=raw,
            capture_output=True,
            timeout=16,
            check=True,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise RecognitionError(
            "Text recognition is unavailable. Check the Tesseract installation."
        ) from exc
    finally:
        OCR.release()
    result = []
    for line in data.decode("utf-8", "replace").splitlines()[1:]:
        row = line.split("\t", 11)
        if len(row) != 12 or row[0] != "5" or not row[11].strip():
            continue
        try:
            if float(row[10]) < 35:
                continue
            x, y, w, h = map(int, row[6:10])
        except ValueError:
            continue
        result.append((row[11].strip(), (x + w / 2) * 100 / width, (y + h / 2) * 100 / height, row[1:5]))
    return result[:2000]


def text_guide(items, question, voice=False):
    # Only name an exact sequence on the same line. Avoid guessing at UI positions.
    norm = lambda s: re.sub(r"[^\w]+", " ", s.casefold()).strip()
    phrase = re.sub(
        r"^(?:(?:can you|please|show me|where is|where s|find|locate|highlight|click|point to|the|tap) )+",
        "",
        norm(question),
    )
    phrase = re.sub(r" (?:on (?:my|the) screen|button|option|link|icon)$", "", phrase)
    points = []
    length = len(phrase.split())
    if 0 < length <= 12:
        for index in range(len(items) - length + 1):
            group = items[index : index + length]
            label = " ".join(row[0] for row in group)
            if norm(label) == phrase and group[-1][3] == group[0][3]:
                points.append(
                    {
                        "label": label[:50],
                        "x": round((group[0][1] + group[-1][1]) / 2, 2),
                        "y": round((group[0][2] + group[-1][2]) / 2, 2),
                    }
                )
            if len(points) == 4:
                break
    if points:
        pos = points[0]
        vertical = ("top", "middle", "bottom")[min(2, int(pos["y"] * 3 / 100))]
        horizontal = ("left", "center", "right")[min(2, int(pos["x"] * 3 / 100))]
        answer = f"I found “{pos['label']}” near the {vertical} {horizontal} of the frame."
    elif items:
        visible = " ".join(row[0] for row in items)[: 220 if voice else 1800]
        answer = "I can read text only. The frame includes “" + visible + "”."
    else:
        answer = "I couldn't read any text. Try a clearer frame or connect a vision model in Model & API."
    return {"answer": answer, "points": points, "engine": "Text recognition"}
