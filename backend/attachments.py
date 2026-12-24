"""Local, private attachment validation and text extraction."""

import io
import math
from email import policy
from email.parser import BytesParser
import shutil
import zipfile
import json
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from time import monotonic

import cv2
import docx
import openpyxl
import pypdf
from PIL import Image, UnidentifiedImageError
from pptx import Presentation

from backend.transcribe import MIN_SIGNAL_PEAK, SAMPLE_RATE, TranscriptionError, WhisperAdapter

MAX_ATTACHMENTS = 5
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_TEXT_PER_FILE = 16_000
MAX_TOTAL_ATTACHMENT_BYTES = 48 * 1024

TEXT_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".css", ".sql", ".go", ".rs", ".java", ".c", ".cpp", ".h", ".sh",
    ".eml", ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".ipynb", ".log", ".yaml", ".yml", ".xml", ".html", ".htm",
}
DOC_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac", ".wma"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
LEGACY_OFFICE_EXTENSIONS = {".doc", ".xls", ".ppt"}

SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | DOC_EXTENSIONS | IMAGE_EXTENSIONS | AUDIO_EXTENSIONS | VIDEO_EXTENSIONS

_PS_OCR = r"""
param([string]$ImgPath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$bytes = [System.IO.File]::ReadAllBytes($ImgPath)
$ms = New-Object System.IO.MemoryStream(,$bytes)
try {
    $ras = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($ms)
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    if (-not $engine) {
        $lang = [Windows.Globalization.Language]::new("en-US")
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
    }
    if (-not $engine) { exit 4 }
    $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    Write-Output $res.Text
} finally {
    $ms.Dispose()
}
"""

_PS_TRANSCODE_WAV = r"""
param([string]$SrcPath, [string]$DstPath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.MediaProperties.MediaEncodingProfile, Windows.Media, ContentType=WindowsRuntime]
$null = [Windows.Media.Transcoding.MediaTranscoder, Windows.Media, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
$asTaskProg = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncActionWithProgress`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
function AwaitProg($WinRtTask) {
    $asTask = $asTaskProg.MakeGenericMethod([double])
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
}
$srcStream = [System.IO.File]::OpenRead($SrcPath)
$dstStream = [System.IO.File]::Open($DstPath, [System.IO.FileMode]::Create, [System.IO.FileAccess]::ReadWrite)
try {
    $srcRas = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($srcStream)
    $dstRas = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($dstStream)
    $profile = [Windows.Media.MediaProperties.MediaEncodingProfile]::CreateWav(
        [Windows.Media.MediaProperties.AudioEncodingQuality]::Low
    )
    $profile.Audio.SampleRate = 16000
    $profile.Audio.ChannelCount = 1
    $profile.Audio.BitsPerSample = 16
    $transcoder = [Windows.Media.Transcoding.MediaTranscoder]::new()
    $prep = Await ($transcoder.PrepareStreamTranscodeAsync($srcRas, $dstRas, $profile)) ([Windows.Media.Transcoding.PrepareTranscodeResult])
    if (-not $prep.CanTranscode) {
        Write-Error ("Cannot transcode: " + $prep.FailureReason)
        exit 2
    }
    AwaitProg ($prep.TranscodeAsync())
    Write-Output "OK"
} finally {
    $srcStream.Dispose()
    $dstStream.Dispose()
}
"""


class AttachmentError(ValueError):
    pass


def validate_filename(name):
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 160
        or not name.isprintable()
        or any(char in name for char in "/\\:")
    ):
        raise AttachmentError("Use a short filename without path separators.")
    return name


def _clip_text(text, limit=MAX_TEXT_PER_FILE):
    cleaned = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rstrip() + "\n[Truncated]"


def _run_ps_script(script_text, *args, timeout=30):
    with tempfile.TemporaryDirectory() as tmpdir:
        ps_path = Path(tmpdir) / "run.ps1"
        ps_path.write_text(script_text, encoding="utf-8")
        return subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_path), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def _ocr_png_bytes(png_bytes):
    if os.name != "nt" and shutil.which("tesseract"):
        result = subprocess.run(["tesseract", "stdin", "stdout"], input=png_bytes,
                                capture_output=True, timeout=25)
        return result.stdout.decode("utf-8", "replace").strip() if result.returncode == 0 else None
    with tempfile.TemporaryDirectory() as tmpdir:
        img_path = Path(tmpdir) / "frame.png"
        img_path.write_bytes(png_bytes)
        result = _run_ps_script(_PS_OCR, str(img_path), timeout=25)
    if result.returncode != 0:
        return None
    return " ".join(result.stdout.split())


def _transcode_to_wav(src_bytes, suffix, dst_wav_path):
    with tempfile.TemporaryDirectory() as tmpdir:
        src_path = Path(tmpdir) / f"input{suffix}"
        src_path.write_bytes(src_bytes)
        if os.name != "nt" and shutil.which("ffmpeg"):
            result = subprocess.run(["ffmpeg", "-nostdin", "-protocol_whitelist", "pipe",
                                     "-i", "pipe:0", "-t", "600", "-vn", "-ar", "16000", "-ac", "1", str(dst_wav_path)],
                                    input=src_bytes, capture_output=True, timeout=45)
            return result.returncode == 0 and dst_wav_path.exists()
        result = _run_ps_script(_PS_TRANSCODE_WAV, str(src_path), str(dst_wav_path), timeout=45)
    return result.returncode == 0 and dst_wav_path.is_file() and dst_wav_path.stat().st_size > 44


def _wav_info(wav_path):
    with wave.open(str(wav_path), "rb") as wav:
        frames = wav.getnframes()
        rate = wav.getframerate()
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        duration = frames / rate if rate else 0.0
        pcm = wav.readframes(min(frames, rate * 120))
    peak = 0.0
    if width == 2 and pcm:
        import array
        samples = array.array("h", pcm)
        if samples:
            peak = max(abs(min(samples)), abs(max(samples))) / 32768.0
    return {"duration": duration, "rate": rate, "channels": channels, "peak": peak}


def _transcribe_wav_file(wav_path, transcriber_adapter):
    if transcriber_adapter is None or not transcriber_adapter.status().get("ready"):
        return None, "Local speech transcription (Whisper) is not configured."
    if isinstance(transcriber_adapter, WhisperAdapter):
        command = [
            str(transcriber_adapter.executable), "-m", str(transcriber_adapter.model),
            "-f", str(wav_path), "-l", "auto", "-nt", "-np", "-ng",
        ]
        try:
            proc = subprocess.run(
                command,
                capture_output=True,
                timeout=90,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AttachmentError("Audio transcription timed out or failed.") from exc
        if proc.returncode != 0:
            raise AttachmentError("Local Whisper could not transcribe this audio.")
        text = " ".join(proc.stdout.decode("utf-8", errors="replace").split())
        return ("" if text == "[BLANK_AUDIO]" else text), None
    # TestTranscriptionAdapter or other adapter: pass raw WAV bytes
    try:
        text = transcriber_adapter.transcribe(wav_path.read_bytes(), lambda: False)
        return text, None
    except TranscriptionError as exc:
        raise AttachmentError(str(exc)) from exc


def _email_text(name, raw):
    if len(raw) > 2 * 1024 * 1024:
        raise AttachmentError("Choose an email smaller than 2 MB.")
    try:
        mail = BytesParser(policy=policy.default).parsebytes(raw)
        body = mail.get_body(preferencelist=("plain", "html"))
        if body is None or body.get_filename() or body.is_attachment():
            raise AttachmentError("Choose an email with a readable message body.")
        content = body.get_content()
        if body.get_content_type() == "text/html":
            content = _extract_text_file(name, content.encode("utf-8"), ".html")
        headers = "\n".join(f"{key}: {mail[key]}" for key in ("From","To","Date","Subject") if mail[key])
        return _extract_text_file(name, (headers + "\n\n" + content).encode("utf-8"), ".txt")
    except AttachmentError:
        raise
    except (ValueError, LookupError, TypeError, RecursionError, AttributeError) as exc:
        raise AttachmentError("This email could not be read.") from exc


def _extract_text_file(name, raw, suffix):
    if suffix == ".eml":
        return _email_text(name, raw)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AttachmentError(f"{name} could not be decoded as UTF-8 text.") from exc
    if any((ord(ch) < 32 and ch not in "\t\n\r") or 127 <= ord(ch) <= 159 for ch in text):
        raise AttachmentError(f"{name} contains binary control characters.")
    if suffix in (".html", ".htm"):
        stripped = re.sub(r"(?is)<(script|style)\b.*?>.*?</\1>", " ", text)
        stripped = re.sub(r"(?s)<[^>]+>", " ", stripped)
        text = " ".join(stripped.split())
    if not text.strip():
        raise AttachmentError(f"{name} is empty.")
    return _clip_text(text)


def _extract_pdf(name, raw):
    if not raw.lstrip().startswith(b"%PDF-"):
        raise AttachmentError(f"{name} is not a valid PDF file.")
    try:
        reader = pypdf.PdfReader(io.BytesIO(raw))
        if reader.is_encrypted and reader.decrypt("") == 0:
            raise AttachmentError(f"{name} is password-protected and cannot be read.")
        parts = []
        total_chars = 0
        has_images = False
        for idx, page in enumerate(reader.pages[:50], 1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                parts.append(f"[Page {idx}]\n{page_text}")
                total_chars += len(page_text)
                if total_chars >= MAX_TEXT_PER_FILE:
                    break
            elif idx <= 10 and getattr(page, "images", None):
                has_images = True
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError(f"{name} could not be parsed as a PDF.") from exc
    if not parts:
        if has_images:
            return f"PDF metadata: {len(reader.pages)} page(s), image-based PDF (no selectable text layer)."
        raise AttachmentError(
            f"No selectable text found in {name}. Scanned or image-only PDFs require a PDF renderer/OCR pipeline."
        )
    return _clip_text("\n\n".join(parts))


def _extract_docx(name, raw):
    try:
        document = docx.Document(io.BytesIO(raw))
        parts = [p.text.strip() for p in document.paragraphs if p.text and p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [" ".join(cell.text.split()) for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
    except Exception as exc:
        raise AttachmentError(f"{name} could not be read as a valid .docx file.") from exc
    if not parts:
        raise AttachmentError(f"{name} contains no readable text.")
    return _clip_text("\n".join(parts))


def _extract_xlsx(name, raw):
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        parts = []
        for sheet in wb.worksheets[:10]:
            rows_out = []
            for row in sheet.iter_rows(max_row=200, values_only=True):
                vals = ["" if v is None else str(v).strip() for v in row]
                if any(vals):
                    rows_out.append(" | ".join(vals))
            if rows_out:
                parts.append(f"[Sheet: {sheet.title}]\n" + "\n".join(rows_out))
        wb.close()
    except Exception as exc:
        raise AttachmentError(f"{name} could not be read as a valid .xlsx workbook.") from exc
    if not parts:
        raise AttachmentError(f"{name} contains no readable spreadsheet cells.")
    return _clip_text("\n\n".join(parts))


def _extract_pptx(name, raw):
    try:
        pres = Presentation(io.BytesIO(raw))
        parts = []
        for idx, slide in enumerate(pres.slides, 1):
            if idx > 60:
                break
            texts = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    t = "\n".join(p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip())
                    if t:
                        texts.append(t)
                if getattr(shape, "has_table", False):
                    for row in shape.table.rows:
                        cells = [" ".join(c.text.split()) for c in row.cells]
                        if any(cells):
                            texts.append(" | ".join(cells))
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    texts.append(f"[Notes] {notes}")
            if texts:
                parts.append(f"[Slide {idx}]\n" + "\n".join(texts))
    except Exception as exc:
        raise AttachmentError(f"{name} could not be read as a valid .pptx presentation.") from exc
    if not parts:
        raise AttachmentError(f"{name} contains no readable slide text.")
    return _clip_text("\n\n".join(parts))


def _extract_image(name, raw):
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(raw)) as img:
            fmt = img.format or "IMAGE"
            width, height = img.size
            if width <= 0 or height <= 0 or width * height > 40_000_000:
                raise AttachmentError(f"{name} has unsupported image dimensions.")
            rgb = img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="PNG")
            png_bytes = buf.getvalue()
    except AttachmentError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise AttachmentError(f"{name} is not a valid or readable image file.") from exc

    ocr_text = _ocr_png_bytes(png_bytes)
    lines = [f"[Image metadata: {fmt}, {width}x{height} px]"]
    if ocr_text is None:
        lines.append("[Local OCR unavailable in this session.]")
    elif ocr_text:
        lines.append(f"[Extracted image text (local OCR)]:\n{ocr_text}")
    else:
        lines.append(
            "[Extracted image text (local OCR): none detected. "
            "Visual scene description is unavailable because no local vision model is installed.]"
        )
    return _clip_text("\n".join(lines))


def _extract_audio(name, raw, suffix, transcriber_adapter):
    with tempfile.TemporaryDirectory() as tmpdir:
        wav_path = Path(tmpdir) / "audio.wav"
        if suffix == ".wav":
            wav_path.write_bytes(raw)
            try:
                info = _wav_info(wav_path)
            except (wave.Error, EOFError, ValueError) as exc:
                raise AttachmentError(f"{name} is not a valid PCM WAV audio file.") from exc
            if info["rate"] != SAMPLE_RATE or info["channels"] != 1:
                converted = Path(tmpdir) / "converted.wav"
                if _transcode_to_wav(raw, suffix, converted):
                    wav_path = converted
                    info = _wav_info(wav_path)
        elif _transcode_to_wav(raw, suffix, wav_path):
            info = _wav_info(wav_path)
        elif suffix in (".mp3", ".ogg", ".flac"):
            # Whisper.cpp handles mp3/ogg/flac natively via file path.
            direct_path = Path(tmpdir) / f"audio{suffix}"
            direct_path.write_bytes(raw)
            transcript, warning = _transcribe_wav_file(direct_path, transcriber_adapter)
            lines = [f"[Audio file: {suffix.lstrip('.').upper()}, {len(raw)} bytes]"]
            if warning:
                lines.append(f"[{warning}]")
            elif transcript:
                lines.append(f"[Audio transcript]:\n{transcript}")
            else:
                lines.append("[Audio transcript: no speech detected (music or silence).]")
            return _clip_text("\n".join(lines))
        else:
            raise AttachmentError(f"{name} could not be decoded as audio on this PC.")

        lines = [f"[Audio metadata: {info['duration']:.1f}s, {info['channels']} ch, {info['rate']} Hz]"]
        if info["peak"] < MIN_SIGNAL_PEAK:
            lines.append("[Audio transcript: no audible signal detected.]")
        else:
            transcript, warning = _transcribe_wav_file(wav_path, transcriber_adapter)
            if warning:
                lines.append(f"[{warning}]")
            elif transcript:
                lines.append(f"[Audio transcript]:\n{transcript}")
            else:
                lines.append("[Audio transcript: no speech detected (music or non-speech audio).]")
        return _clip_text("\n".join(lines))


def _extract_video(name, raw, suffix, transcriber_adapter):
    with tempfile.TemporaryDirectory() as tmpdir:
        vid_path = Path(tmpdir) / f"video{suffix}"
        vid_path.write_bytes(raw)
        cap = cv2.VideoCapture(str(vid_path))
        if not cap.isOpened():
            cap.release()
            raise AttachmentError(f"{name} could not be opened as a valid video file.")
        try:
            reported_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
            frame_count = int(reported_count) if math.isfinite(reported_count) and reported_count > 0 else 0
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            if width <= 0 or height <= 0:
                raise AttachmentError(f"{name} contains no readable video frames.")
            fps = fps if math.isfinite(fps) and fps > 0 else 0.0
            duration = frame_count / fps if frame_count > 0 and fps else None
            sample_indices = (
                sorted({int(frame_count * frac) for frac in (0.1, 0.4, 0.7, 0.9)})
                if frame_count >= 4 else list(range(max(1, min(frame_count, 3))))
            )
            ocr_snippets, seen_text, decoded_at = [], set(), []
            ocr_completed = frames_with_text = 0
            for idx in sample_indices:
                if frame_count > 1:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, min(idx, frame_count - 1))
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                # The requested seek is not necessarily what the decoder returned.
                next_frame = cap.get(cv2.CAP_PROP_POS_FRAMES)
                observed = int(next_frame) - 1 if math.isfinite(next_frame) and next_frame >= 1 else None
                at = ("position unavailable" if observed is None else
                      f"~{observed / fps:.1f}s" if fps else f"frame {observed}")
                decoded_at.append(at)
                ok_enc, png_arr = cv2.imencode(".png", frame)
                if ok_enc:
                    text = _ocr_png_bytes(png_arr.tobytes())
                    ocr_completed += int(text is not None)
                    frames_with_text += int(bool(text))
                    if text and text not in seen_text:
                        seen_text.add(text)
                        ocr_snippets.append(f"[{at}] {text}")
        finally:
            cap.release()

        duration_label = f"{duration:.1f}s" if duration is not None else "duration unknown"
        fps_label = f"{fps:.1f} fps" if fps else "frame rate unknown"
        where = "; sample positions: " + ", ".join(decoded_at) if decoded_at else ""
        lines = [f"[Video metadata: {width}x{height} px, {duration_label}, {fps_label}]",
                 f"[Visual coverage: sampled text extraction only, not full-motion analysis. "
                 f"Decoded {len(decoded_at)} of {len(sample_indices)} sample reads{where}. "
                 f"OCR completed on {ocr_completed}; text found on {frames_with_text}.]"]
        wav_path = Path(tmpdir) / "video_audio.wav"
        if _transcode_to_wav(raw, suffix, wav_path):
            info = _wav_info(wav_path)
            decoded = f"decoded {info['duration']:.1f}s"
            if info["peak"] >= MIN_SIGNAL_PEAK:
                transcript, warning = _transcribe_wav_file(wav_path, transcriber_adapter)
                if warning:
                    lines.append(f"[Audio coverage: {decoded}; transcription unavailable.]")
                    lines.append(f"[{warning}]")
                elif transcript:
                    lines.append(f"[Audio coverage: {decoded}; transcribed.]")
                    lines.append(f"[Video audio transcript]:\n{transcript}")
                else:
                    lines.append(f"[Audio coverage: {decoded}; no speech detected by transcriber.]")
            else:
                lines.append(f"[Audio coverage: {decoded}; no audible signal in the checked window; not transcribed.]")
        else:
            lines.append("[Audio coverage: audio track could not be decoded or was absent.]")

        if ocr_snippets:
            lines.append("[On-screen text from sampled frames (local OCR)]:\n" + "\n".join(ocr_snippets))
        elif ocr_completed:
            lines.append("[On-screen text (local OCR): none detected on frames where OCR completed.]")
        else:
            lines.append("[On-screen text (local OCR): no OCR result available.]")
        return _clip_text("\n".join(lines))


def validate_archive(raw):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            if len(members) > 2500 or sum(x.file_size for x in members) > 64 * 1024 * 1024:
                raise AttachmentError("Expanded Office document is too large.")
    except zipfile.BadZipFile as exc:
        raise AttachmentError("Invalid Office document.") from exc


def extract_attachment(name, raw, *, transcriber_adapter=None):
    """Validate and extract readable content from a local attachment."""
    name = validate_filename(name)
    if not raw:
        raise AttachmentError(f"{name} is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise AttachmentError(f"{name} exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB upload limit.")
    suffix = Path(name).suffix.lower()
    if suffix in LEGACY_OFFICE_EXTENSIONS:
        raise AttachmentError(f"Legacy {suffix} files are not supported. Save as .docx, .xlsx, .pptx, or .pdf.")
    if suffix not in SUPPORTED_EXTENSIONS:
        raise AttachmentError(f"Unsupported file format ({suffix or 'no extension'}) for {name}.")
    if suffix in {".docx", ".xlsx", ".pptx"}:
        validate_archive(raw)
    if suffix in TEXT_EXTENSIONS:
        content = _extract_text_file(name, raw, suffix)
    elif suffix == ".pdf":
        content = _extract_pdf(name, raw)
    elif suffix == ".docx":
        content = _extract_docx(name, raw)
    elif suffix == ".xlsx":
        content = _extract_xlsx(name, raw)
    elif suffix == ".pptx":
        content = _extract_pptx(name, raw)
    elif suffix in IMAGE_EXTENSIONS:
        content = _extract_image(name, raw)
    elif suffix in AUDIO_EXTENSIONS:
        content = _extract_audio(name, raw, suffix, transcriber_adapter)
    elif suffix in VIDEO_EXTENSIONS:
        content = _extract_video(name, raw, suffix, transcriber_adapter)
    else:
        raise AttachmentError(f"Unsupported file format for {name}.")
    return {"name": name, "content": content}
