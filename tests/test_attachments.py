import io
import os
import struct
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import cv2
import docx
import numpy as np
import openpyxl
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation

from backend.attachments import AttachmentError, extract_attachment
from backend.transcribe import TestTranscriptionAdapter, WhisperAdapter


def make_simple_pdf(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def make_empty_page_pdf() -> bytes:
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def make_docx_bytes(lines) -> bytes:
    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_xlsx_bytes(rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Budget"
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def make_pptx_bytes(slides) -> bytes:
    pres = Presentation()
    layout = pres.slide_layouts[1]
    for title, body in slides:
        slide = pres.slides.add_slide(layout)
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
    buf = io.BytesIO()
    pres.save(buf)
    return buf.getvalue()


def make_png_with_text(text: str) -> bytes:
    img = Image.new("RGB", (640, 180), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf" if os.name == "nt" else "DejaVuSans.ttf", 40)
    draw.text((24, 60), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_spoken_wav(text: str) -> bytes:
    if os.name != "nt":
        from backend.files_gen import build_audio_from_text
        return build_audio_from_text(text)[2]
    with tempfile.TemporaryDirectory() as tmpdir:
        wav_path = Path(tmpdir) / "speech.wav"
        ps_path = Path(tmpdir) / "tts.ps1"
        ps_path.write_text(
            """
param([string]$Text, [string]$OutPath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Foundation, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$synth = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::new()
$stream = Await ($synth.SynthesizeTextToStreamAsync($Text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
$reader = [Windows.Storage.Streams.DataReader]::new($stream.GetInputStreamAt(0))
$size = [uint32]$stream.Size
$null = Await ($reader.LoadAsync($size)) ([uint32])
$bytes = New-Object byte[] $size
$reader.ReadBytes($bytes)
[System.IO.File]::WriteAllBytes($OutPath, $bytes)
""",
            encoding="utf-8",
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_path), text, str(wav_path)],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if res.returncode != 0 or not wav_path.is_file():
            raise RuntimeError(f"TTS failed: {res.stderr}")
        return wav_path.read_bytes()


def make_mp4_with_text(text: str) -> bytes:
    with tempfile.TemporaryDirectory() as tmpdir:
        vid_path = Path(tmpdir) / "clip.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(vid_path), fourcc, 5.0, (640, 240))
        img = Image.new("RGB", (640, 240), "white")
        draw = ImageDraw.Draw(img)
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf" if os.name == "nt" else "DejaVuSans.ttf", 38)
        draw.text((24, 90), text, fill="black", font=font)
        frame = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        for _ in range(10):
            writer.write(frame)
        writer.release()
        return vid_path.read_bytes()


class AttachmentExtractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parent.parent
        whisper_exe = root / "whisper" / "whisper-cli.exe"
        whisper_model = root / "models" / "ggml-base.bin"
        cls.whisper = (
            WhisperAdapter(whisper_exe, whisper_model)
            if whisper_exe.is_file() and whisper_model.is_file()
            else TestTranscriptionAdapter()
        )

    def test_text_and_markdown_extraction_and_validation(self):
        txt = extract_attachment("notes.txt", b"Action items: finish tests.")
        self.assertIn("finish tests", txt["content"])
        md = extract_attachment("guide.md", b"# Heading\nUse local models.")
        self.assertIn("Use local models", md["content"])
        with self.assertRaises(AttachmentError):
            extract_attachment("empty.txt", b"   \n")
        with self.assertRaises(AttachmentError):
            extract_attachment("binary.txt", b"\x00\x01\x02\x03")

    def test_pdf_and_office_extraction(self):
        pdf_bytes = make_simple_pdf("Umar Mukthar Resume 2026 Python Engineer")
        pdf = extract_attachment("resume.pdf", pdf_bytes)
        self.assertIn("Umar Mukthar Resume 2026", pdf["content"])

        with self.assertRaises(AttachmentError):
            extract_attachment("scanned.pdf", make_empty_page_pdf())
        with self.assertRaises(AttachmentError):
            extract_attachment("broken.pdf", b"not a pdf")

        doc = extract_attachment("spec.docx", make_docx_bytes(["Architecture Spec", "Local SQLite store"]))
        self.assertIn("Local SQLite store", doc["content"])

        xls = extract_attachment("budget.xlsx", make_xlsx_bytes([["Item", "Cost"], ["Server", 0]]))
        self.assertIn("Budget", xls["content"])
        self.assertIn("Server | 0", xls["content"])

        ppt = extract_attachment("deck.pptx", make_pptx_bytes([("Q4 Plan", "Ship local voice")]))
        self.assertIn("Ship local voice", ppt["content"])

        with self.assertRaises(AttachmentError):
            extract_attachment("old.doc", b"legacy")
        with self.assertRaises(AttachmentError):
            extract_attachment("archive.zip", b"PK\x03\x04")

    def test_image_audio_and_video_extraction(self):
        png = extract_attachment("invoice.png", make_png_with_text("Invoice Total 4500 INR"))
        self.assertIn("640x180", png["content"])
        self.assertIn("4500", png["content"])

        blank = Image.new("RGB", (64, 64), "blue")
        buf = io.BytesIO()
        blank.save(buf, format="PNG")
        blank_res = extract_attachment("blue.png", buf.getvalue())
        self.assertIn("64x64", blank_res["content"])
        self.assertIn("no local vision model", blank_res["content"].lower())

        with self.assertRaises(AttachmentError):
            extract_attachment("corrupt.png", b"not-an-image")

        spoken_wav = make_spoken_wav("Hello Umar, cricket match starts at five.")
        audio = extract_attachment("voice.wav", spoken_wav, transcriber_adapter=self.whisper)
        self.assertIn("Audio metadata:", audio["content"])
        self.assertRegex(audio["content"].lower(), r"cricket|hello|omar|umar|simulated")

        video = extract_attachment("demo.mp4", make_mp4_with_text("Slide 2026 Demo"), transcriber_adapter=self.whisper)
        self.assertIn("640x240", video["content"])
        self.assertIn("2026", video["content"])
