"""Local, private document/audio creation and PDF/image conversion."""

import base64
import html
import io
import csv
import mimetypes
import shutil
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import wave
from pathlib import Path

import docx
import httpx
import pypdf
from docx.oxml.ns import qn
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from backend.attachments import IMAGE_EXTENSIONS


MAX_PDF_RENDER_PAGES = 15

_PDF_EXCLUDE = re.compile(r"^\s*(?:how\s+(?:do|can|to)|what\s+is|why|explain)\b", re.I)
_IMAGE_TO_PDF = re.compile(
    r"\b(?:convert|turn|save|export|make)\b.{0,45}\b(?:image|photo|picture|png|jpe?g|webp|bmp|gif)\b.{0,25}\b(?:to|into|as)\s+(?:a\s+)?pdf\b|"
    r"\bimage\s+to\s+pdf\b",
    re.I,
)
_PDF_TO_IMAGES = re.compile(
    r"\b(?:convert|turn|save|export|extract|render)\b.{0,45}\bpdf\b.{0,25}\b(?:to|into|as)\s+(?:png|jpe?g|images?|pages?)\b|"
    r"\bpdf\s+(?:pages?\s+)?to\s+(?:png|jpe?g|images?)\b",
    re.I,
)
_CREATE_PDF = re.compile(
    r"\b(?:create|generate|make|export|save|write|download)\b.{0,45}\b(?:a\s+|this\s+|as\s+|into\s+)?pdf\b",
    re.I,
)
_CREATE_DOCX = re.compile(
    r"\b(?:create|generate|make|export|save|write|download)\b.{0,45}\b(?:a\s+|this\s+|as\s+|into\s+)?(?:word(?:\s+doc(?:ument)?)?|docx)\b",
    re.I,
)
_CREATE_AUDIO = re.compile(
    r"\b(?:create|generate|make|export|save|convert|turn)\b.{0,45}\b(?:an?\s+)?(?:audio(?:\s+file)?|wav|mp3|voice\s+clip)\b|"
    r"\btext\s+to\s+(?:speech|audio|wav|mp3)\b",
    re.I,
)
_CREATE_IMAGE = re.compile(
    r"\b(?:create|generate|draw|design|make|render|paint|sketch|illustrate)\b.{0,45}\b(?:an?\s+)?(?:image|picture|photo|artwork|illustration|poster|banner|logo|diagram|chart|graph|visual)\b",
    re.I,
)

_SCRIPT_LANGS = [
    (re.compile(r"[\u0b80-\u0bff]"), "ta", "Tamil"),
    (re.compile(r"[\u0900-\u097f]"), "hi", "Hindi"),
    (re.compile(r"[\u0c00-\u0c7f]"), "te", "Telugu"),
    (re.compile(r"[\u0c80-\u0cff]"), "kn", "Kannada"),
    (re.compile(r"[\u0d00-\u0d7f]"), "ml", "Malayalam"),
    (re.compile(r"[\u0980-\u09ff]"), "bn", "Bengali"),
    (re.compile(r"[\u0600-\u06ff]"), "ar", "Arabic"),
    (re.compile(r"[\u3040-\u30ff]"), "ja", "Japanese"),
    (re.compile(r"[\uac00-\ud7af]"), "ko", "Korean"),
    (re.compile(r"[\u4e00-\u9fff]"), "zh", "Chinese"),
    (re.compile(r"[\u0400-\u04ff]"), "ru", "Russian"),
]

_PS_LIST_VOICES = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Foundation, ContentType=WindowsRuntime]
[Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | ForEach-Object {
    Write-Output ($_.Language + "`t" + $_.DisplayName)
}
"""

_PS_TTS_WAV = r"""
param([string]$TextPath, [string]$OutWavPath, [string]$TargetLang)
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
$text = [System.IO.File]::ReadAllText($TextPath, [System.Text.Encoding]::UTF8)
$synth = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::new()
if ($TargetLang) {
    $voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object {
        ($_.Language.ToLower().Split('-')[0]) -eq $TargetLang.ToLower()
    } | Select-Object -First 1
    if (-not $voice) {
        Write-Error ("NO_VOICE:" + $TargetLang)
        exit 3
    }
    $synth.Voice = $voice
}
$stream = Await ($synth.SynthesizeTextToStreamAsync($text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
$reader = [Windows.Storage.Streams.DataReader]::new($stream.GetInputStreamAt(0))
$size = [uint32]$stream.Size
$null = Await ($reader.LoadAsync($size)) ([uint32])
$bytes = New-Object byte[] $size
$reader.ReadBytes($bytes)
[System.IO.File]::WriteAllBytes($OutWavPath, $bytes)
"""

_PS_WAV_TO_MP3 = r"""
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
    $profile = [Windows.Media.MediaProperties.MediaEncodingProfile]::CreateMp3([Windows.Media.MediaProperties.AudioEncodingQuality]::Medium)
    $transcoder = [Windows.Media.Transcoding.MediaTranscoder]::new()
    $prep = Await ($transcoder.PrepareStreamTranscodeAsync($srcRas, $dstRas, $profile)) ([Windows.Media.Transcoding.PrepareTranscodeResult])
    if (-not $prep.CanTranscode) {
        Write-Error ("CANNOT_MP3:" + $prep.FailureReason)
        exit 2
    }
    AwaitProg ($prep.TranscodeAsync())
} finally {
    $srcStream.Dispose()
    $dstStream.Dispose()
}
"""

_PS_PDF_TO_IMAGES = r"""
param([string]$PdfPath, [string]$OutDir, [int]$MaxPages)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
$asTaskAction = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
function AwaitAction($WinRtTask) {
    $netTask = $asTaskAction.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
}
$bytes = [System.IO.File]::ReadAllBytes($PdfPath)
$ms = New-Object System.IO.MemoryStream(,$bytes)
try {
    $ras = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($ms)
    $doc = Await ([Windows.Data.Pdf.PdfDocument]::LoadFromStreamAsync($ras)) ([Windows.Data.Pdf.PdfDocument])
    $count = [Math]::Min([int]$doc.PageCount, $MaxPages)
    for ($i = 0; $i -lt $count; $i++) {
        $page = $doc.GetPage([uint32]$i)
        $outPath = Join-Path $OutDir ("page_" + ($i + 1) + ".png")
        $outStream = [System.IO.File]::Open($outPath, [System.IO.FileMode]::Create, [System.IO.FileAccess]::ReadWrite)
        try {
            $outRas = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($outStream)
            AwaitAction ($page.RenderToStreamAsync($outRas))
        } finally {
            $outStream.Dispose()
            $page.Dispose()
        }
    }
    Write-Output ("PAGES:" + $count + " TOTAL:" + $doc.PageCount)
} finally {
    $ms.Dispose()
}
"""


class FileGenerationError(Exception):
    pass


class FileGenerationBlocked(FileGenerationError):
    pass


def detect_file_action(message):
    if not message or _PDF_EXCLUDE.search(message):
        return None
    if _IMAGE_TO_PDF.search(message):
        return "image_to_pdf"
    if _PDF_TO_IMAGES.search(message):
        return "pdf_to_images"
    if _CREATE_PDF.search(message):
        return "create_pdf"
    if _CREATE_DOCX.search(message):
        return "create_docx"
    if re.search(r"\b(?:create|generate|make|export|save|write|download|build)\b", message, re.I):
        for fmt, pattern in (("xlsx", "excel|xlsx|spreadsheet"), ("pptx", "powerpoint|pptx|presentation|slide deck"),
                             ("csv", "csv"), ("md", "markdown|md file"), ("json", "json"), ("txt", "txt|text file")):
            if re.search(r"\b(?:" + pattern + r")\b", message, re.I):
                return "create_" + fmt
    if _CREATE_AUDIO.search(message):
        return "create_audio"
    if _CREATE_IMAGE.search(message):
        return "create_image"
    return None


def _run_ps(script, *args, timeout=45):
    with tempfile.TemporaryDirectory() as tmpdir:
        ps_path = Path(tmpdir) / "task.ps1"
        ps_path.write_text(script, encoding="utf-8")
        return subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_path), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def _safe_stem(name, default="document"):
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(name or default).stem).strip("-")
    return (stem or default)[:48]


def _inline_html(text):
    escaped = html.escape(text, quote=False)
    escaped = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", escaped)
    return escaped


def _markdown_to_safe_html(title, text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    parts = []
    in_ul = False
    in_ol = False
    in_code = False

    def close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            parts.append("</ul>")
            in_ul = False
        if in_ol:
            parts.append("</ol>")
            in_ol = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            close_lists()
            if not in_code:
                parts.append("<pre><code>")
                in_code = True
            else:
                parts.append("</code></pre>")
                in_code = False
            continue
        if in_code:
            parts.append(html.escape(line) + "\n")
            continue
        if not stripped:
            close_lists()
            continue
        if m := re.match(r"^(#{1,4})\s+(.+)$", stripped):
            close_lists()
            lvl = len(m.group(1))
            parts.append(f"<h{lvl}>{_inline_html(m.group(2))}</h{lvl}>")
        elif m := re.match(r"^[-*+]\s+(.+)$", stripped):
            if in_ol:
                parts.append("</ol>")
                in_ol = False
            if not in_ul:
                parts.append("<ul>")
                in_ul = True
            parts.append(f"<li>{_inline_html(m.group(1))}</li>")
        elif m := re.match(r"^\d+[.)]\s+(.+)$", stripped):
            if in_ul:
                parts.append("</ul>")
                in_ul = False
            if not in_ol:
                parts.append("<ol>")
                in_ol = True
            parts.append(f"<li>{_inline_html(m.group(1))}</li>")
        else:
            close_lists()
            parts.append(f"<p>{_inline_html(stripped)}</p>")
    close_lists()
    if in_code:
        parts.append("</code></pre>")

    body = "\n".join(parts)
    safe_title = html.escape(title)
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{safe_title}</title>
<style>
  @page {{ size: A4; margin: 18mm; }}
  body {{
    font-family: "Nirmala UI", "Segoe UI", "Malgun Gothic", "MS Gothic", "SimSun", sans-serif;
    overflow-wrap: anywhere; color: #162220;
    font-size: 11.5pt;
    line-height: 1.55;
  }}
  h1, h2, h3, h4 {{ margin: 0.9em 0 0.35em; color: #103b33; }}
  h1 {{ font-size: 17pt; margin-top: 0; }}
  p {{ margin: 0.45em 0; }}
  ul, ol {{ margin: 0.45em 0; padding-left: 1.4em; }}
  li {{ margin: 0.25em 0; }}
  code {{ font-family: Consolas, monospace; background: #eff3f1; padding: 0.1em 0.3em; border-radius: 3px; }}
  pre {{ background: #f3f6f5; padding: 10px 12px; border-radius: 6px; white-space: pre-wrap; }}
</style></head><body>{body}</body></html>"""


def build_pdf_from_text(title, text, filename="document.pdf"):
    if not text or not text.strip():
        raise FileGenerationError("Cannot create an empty PDF.")
    doc_html = _markdown_to_safe_html(title, text)
    if os.name != "nt":
        from weasyprint import HTML
        data = HTML(string=doc_html).write_pdf()
        if not pypdf.PdfReader(io.BytesIO(data)).pages:
            raise FileGenerationError("No pages rendered.")
        return filename, "application/pdf", data
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        html_path = tmp / "doc.html"
        pdf_path = tmp / "doc.pdf"
        html_path.write_text(doc_html, encoding="utf-8")
        helper = (
            "from playwright.sync_api import sync_playwright; "
            "import sys; "
            "p = sync_playwright().start(); "
            "b = p.chromium.launch(headless=True); "
            "pg = b.new_page(); "
            "pg.goto(sys.argv[1], wait_until='load'); "
            "pg.pdf(path=sys.argv[2], format='A4', print_background=True); "
            "b.close(); p.stop()"
        )
        proc = subprocess.run(
            [sys.executable, "-c", helper, html_path.as_uri(), str(pdf_path)],
            capture_output=True,
            text=True,
            timeout=45,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not pdf_path.is_file():
            raise FileGenerationBlocked("PDF rendering via local Chromium is unavailable.")
        pdf_bytes = pdf_path.read_bytes()
    try:
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        if len(reader.pages) < 1:
            raise ValueError("No pages rendered.")
    except Exception as exc:
        raise FileGenerationError("Generated PDF could not be verified.") from exc
    return filename, "application/pdf", pdf_bytes


def build_docx_from_text(title, text, filename="document.docx"):
    if not text or not text.strip():
        raise FileGenerationError("Cannot create an empty Word document.")
    doc = docx.Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Nirmala UI"
    rpr = normal_style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        from docx.oxml import OxmlElement
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), "Nirmala UI")

    def add_formatted_runs(paragraph, raw_line):
        tokens = re.split(r"(\*\*[^*\n]+\*\*|`[^`\n]+`)", raw_line)
        for tok in tokens:
            if not tok:
                continue
            if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
                run = paragraph.add_run(tok[2:-2])
                run.bold = True
            elif tok.startswith("`") and tok.endswith("`") and len(tok) > 2:
                run = paragraph.add_run(tok[1:-1])
                run.font.name = "Consolas"
            else:
                run = paragraph.add_run(tok)

    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("```"):
            continue
        if m := re.match(r"^(#{1,4})\s+(.+)$", stripped):
            p = doc.add_heading(level=min(3, len(m.group(1))))
            add_formatted_runs(p, m.group(2))
        elif m := re.match(r"^[-*+]\s+(.+)$", stripped):
            p = doc.add_paragraph(style="List Bullet")
            add_formatted_runs(p, m.group(1))
        elif m := re.match(r"^\d+[.)]\s+(.+)$", stripped):
            p = doc.add_paragraph(style="List Number")
            add_formatted_runs(p, m.group(1))
        else:
            p = doc.add_paragraph()
            add_formatted_runs(p, stripped)

    buf = io.BytesIO()
    doc.save(buf)
    data = buf.getvalue()
    # Verify readable output
    verify = docx.Document(io.BytesIO(data))
    if not any(p.text.strip() for p in verify.paragraphs):
        raise FileGenerationError("Generated Word document had no readable paragraphs.")
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return filename, mime, data


_CACHED_TTS_LANGS = None


def installed_tts_languages():
    global _CACHED_TTS_LANGS
    if _CACHED_TTS_LANGS is not None:
        return dict(_CACHED_TTS_LANGS)
    res = _run_ps(_PS_LIST_VOICES, timeout=15)
    if res.returncode != 0:
        return {}
    langs = {}
    for line in res.stdout.splitlines():
        if "\t" in line:
            tag, name = line.split("\t", 1)
            code = tag.strip().lower().split("-")[0]
            if code and code not in langs:
                langs[code] = name.strip()
    if langs:
        _CACHED_TTS_LANGS = dict(langs)
    return langs


def detect_speech_language(text):
    for pattern, code, label in _SCRIPT_LANGS:
        if pattern.search(text):
            return code, label
    lower = text.lower()
    if re.search(r"[¿¡ñ]", lower) or re.search(r"\b(hola|gracias|buenos|cómo|español|francia|madrid)\b", lower):
        return "es", "Spanish"
    if re.search(r"\b(bonjour|merci|comment|français)\b", lower):
        return "fr", "French"
    if re.search(r"\b(hallo|danke|guten|deutsch)\b", lower):
        return "de", "German"
    return "en", "English"


def build_audio_from_text(text, *, fmt="wav", filename=None):
    clean = " ".join(re.sub(r"[`*_#>]", " ", text or "").split())
    if not clean:
        raise FileGenerationError("Cannot create audio from empty text.")
    lang_code, lang_label = detect_speech_language(clean)
    if os.name != "nt":
        from backend.tts_engine import _synthesize_local_wav
        _, audio, _ = _synthesize_local_wav(clean[:3000], lang_code, lang_label)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audio.wav"
            path.write_bytes(audio)
            if fmt == "mp3":
                if not shutil.which("ffmpeg"):
                    raise FileGenerationBlocked("Install FFmpeg to encode MP3 audio.")
                subprocess.run(["ffmpeg", "-nostdin", "-i", str(path), str(path.with_suffix(".mp3"))],
                               capture_output=True, check=True, timeout=30)
                return filename or "speech.mp3", "audio/mpeg", path.with_suffix(".mp3").read_bytes()
            return filename or "speech.wav", "audio/wav", path.read_bytes()
    voices = installed_tts_languages()
    if lang_code not in voices:
        installed = ", ".join(sorted(voices)) or "none"
        raise FileGenerationBlocked(
            f"Audio generation for {lang_label} is blocked because no local {lang_label} TTS voice "
            f"is installed on this Windows PC (installed voice languages: {installed})."
        )
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        txt_path = tmp / "speech.txt"
        wav_path = tmp / "speech.wav"
        txt_path.write_text(clean[:3000], encoding="utf-8")
        res = _run_ps(_PS_TTS_WAV, str(txt_path), str(wav_path), lang_code, timeout=30)
        if res.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size <= 44:
            raise FileGenerationBlocked("Local Windows speech synthesis failed for this text.")
        with wave.open(str(wav_path), "rb") as w:
            if w.getnframes() <= 0:
                raise FileGenerationError("Synthesized audio file had no frames.")
        if fmt == "mp3":
            mp3_path = tmp / "speech.mp3"
            mp3_res = _run_ps(_PS_WAV_TO_MP3, str(wav_path), str(mp3_path), timeout=30)
            if mp3_res.returncode == 0 and mp3_path.is_file() and mp3_path.stat().st_size > 128:
                return filename or "speech.mp3", "audio/mpeg", mp3_path.read_bytes()
            raise FileGenerationBlocked("MP3 conversion failed locally; request WAV instead.")
        return filename or "speech.wav", "audio/wav", wav_path.read_bytes()


def convert_image_to_pdf(src_name, img_bytes):
    ext = Path(src_name).suffix.lower()
    if ext not in IMAGE_EXTENSIONS:
        raise FileGenerationError(f"{src_name} is not a supported image.")
    try:
        with Image.open(io.BytesIO(img_bytes)) as img:
            if img.mode in ("RGBA", "LA", "P"):
                rgba = img.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[-1])
                rgb = bg
            else:
                rgb = img.convert("RGB")
            out = io.BytesIO()
            rgb.save(out, format="PDF", resolution=150.0)
            pdf_bytes = out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise FileGenerationError(f"{src_name} could not be converted to PDF.") from exc
    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    if len(reader.pages) < 1:
        raise FileGenerationError("Converted PDF has no pages.")
    out_name = f"{_safe_stem(src_name, 'image')}.pdf"
    return out_name, "application/pdf", pdf_bytes


def convert_pdf_to_images(src_name, pdf_bytes):
    if not pdf_bytes.lstrip().startswith(b"%PDF-"):
        raise FileGenerationError(f"{src_name} is not a valid PDF.")
    try:
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        if reader.is_encrypted and reader.decrypt("") == 0:
            raise FileGenerationBlocked(f"{src_name} is password-protected and cannot be rendered.")
    except FileGenerationBlocked:
        raise
    except Exception as exc:
        raise FileGenerationError(f"{src_name} could not be opened as a PDF.") from exc

    if os.name != "nt":
        import pypdfium2
        outputs = []
        with pypdfium2.PdfDocument(pdf_bytes) as pdf:
            for i in range(min(len(pdf), MAX_PDF_RENDER_PAGES)):
                page = pdf[i]
                scale = min(2, 2000 / max(page.get_size()))
                buf = io.BytesIO()
                page.render(scale=scale).to_pil().save(buf, "PNG")
                outputs.append((f"{_safe_stem(src_name)}_page_{i+1}.png", "image/png", buf.getvalue()))
        if not outputs:
            raise FileGenerationError("No pages rendered.")
        return outputs
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        pdf_path = tmp / "input.pdf"
        out_dir = tmp / "pages"
        out_dir.mkdir()
        pdf_path.write_bytes(pdf_bytes)
        res = _run_ps(_PS_PDF_TO_IMAGES, str(pdf_path), str(out_dir), str(MAX_PDF_RENDER_PAGES), timeout=45)
        if res.returncode != 0:
            raise FileGenerationBlocked("Local PDF-to-image rendering (Windows.Data.Pdf) failed.")
        outputs = []
        stem = _safe_stem(src_name, "page")
        for img_path in sorted(out_dir.glob("page_*.png"), key=lambda p: int(p.stem.split("_")[1])):
            raw = img_path.read_bytes()
            with Image.open(io.BytesIO(raw)) as probe:
                probe.verify()
            outputs.append((f"{stem}_{img_path.name}", "image/png", raw))
    if not outputs:
        raise FileGenerationError(f"No pages were rendered from {src_name}.")
    return outputs


def _load_ui_font(size):
    for candidate in (
        r"C:\Windows\Fonts\Nirmala.ttc",
        r"C:\Windows\Fonts\seguisb.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _local_poster_png(prompt: str, caption: str = "") -> bytes:
    """Create a clean 1024x640 local diagram/poster PNG using Pillow & Matplotlib offline."""
    w, h = 1024, 640
    # Use Matplotlib bar/line visual if user asked for chart/graph with numeric pairs
    pairs = re.findall(r"([A-Za-z][A-Za-z0-9 _-]{1,18})\s*[:=]\s*(-?\d+(?:\.\d+)?)", prompt)
    if re.search(r"\b(?:chart|graph|plot|bar|data)\b", prompt, re.I) and len(pairs) >= 2:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        labels = [p[0].strip() for p in pairs[:10]]
        vals = [float(p[1]) for p in pairs[:10]]
        fig, ax = plt.subplots(figsize=(10.24, 6.4), dpi=100)
        fig.patch.set_facecolor("#0f141d")
        ax.set_facecolor("#141b26")
        bars = ax.bar(labels, vals, color="#0a84ff", edgecolor="#66b2ff", linewidth=1.2)
        ax.bar_label(bars, padding=4, color="#eef2f7", fontsize=10)
        ax.set_title(prompt[:72], color="#ffffff", fontsize=14, pad=14, fontweight="bold")
        ax.tick_params(colors="#cbd5e1")
        for spine in ax.spines.values():
            spine.set_color("#2d3748")
        ax.grid(axis="y", color="#2d3748", linestyle="--", alpha=0.5)
        buf = io.BytesIO()
        plt.tight_layout()
        fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
        plt.close(fig)
        return buf.getvalue()

    img = Image.new("RGB", (w, h), (13, 19, 31))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(12 + 24 * t)
        g = int(20 + 38 * t)
        b = int(38 + 64 * (1 - 0.35 * t))
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    draw.ellipse([680, -90, 1140, 360], fill=(22, 92, 185))
    draw.ellipse([-120, 380, 320, 760], fill=(16, 68, 138))
    draw.rounded_rectangle([56, 56, w - 56, h - 56], radius=28, fill=(18, 25, 38), outline=(52, 118, 214), width=2)

    title_font = _load_ui_font(34)
    body_font = _load_ui_font(22)
    tag_font = _load_ui_font(16)
    draw.text((92, 92), "OXYGEN / SLASH VISUAL STUDIO", fill=(102, 178, 255), font=tag_font)
    title = re.sub(r"^(?:create|generate|draw|design|make|render|paint)\s+(?:an?\s+)?(?:image|picture|poster|diagram|illustration)\s*(?:of|for|about)?\s*", "", prompt.strip(), flags=re.I).strip() or prompt.strip()
    wrapped_title = textwrap.wrap(title[:120], width=36)[:3]
    y_cursor = 140
    for line in wrapped_title:
        draw.text((92, y_cursor), line, fill=(244, 247, 252), font=title_font)
        y_cursor += 46
    note = (caption or "Local vector/Pillow visual render. Configure a Gemini or OpenAI API key in Settings for cloud photorealistic generation.")[:280]
    y_cursor += 20
    for line in textwrap.wrap(note, width=56)[:6]:
        draw.text((92, y_cursor), line, fill=(184, 196, 214), font=body_font)
        y_cursor += 32

    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def build_generated_image(prompt: str, cfg: dict | None = None, *, summary: str = "", cancelled=None, local_visitor=False) -> tuple[str, str, bytes, str]:
    """Opt-in local diffusion is exclusive; otherwise preserve existing image routes."""
    from backend import local_images
    if local_images.selected():
        try:
            png = local_images.generate(prompt, cancelled=cancelled)
        except local_images.LocalImageError as exc:
            raise FileGenerationBlocked(str(exc)) from None
        return "oxygen-local-image.png", "image/png", png, "Generated on this computer with the local SD 1.5 image model."
    cfg = cfg or {}
    if local_visitor:
        # Local account chat BYOK does not authorize image-provider charges or forwarding.
        cfg = {}
    elif os.getenv("BOT_HOSTED") == "1":
        cfg = {"openai_api_key": os.getenv("OPENAI_API_KEY"), "gemini_api_key": os.getenv("GEMINI_API_KEY")}
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        raise FileGenerationError("Enter a visual description to generate an image.")

    openai_key = (cfg.get("openai_api_key") or "").strip()
    gemini_key = (cfg.get("gemini_api_key") or "").strip()
    provider = cfg.get("provider") or "ollama"

    if openai_key and (provider == "openai" or not gemini_key):
        base = (cfg.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
        resp = httpx.post(
            f"{base}/images/generations",
            headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
            json={"model": "gpt-image-1", "prompt": clean_prompt[:1000], "size": "1024x1024"},
            timeout=60,
        )
        if resp.status_code == 200:
            item = (resp.json().get("data") or [{}])[0]
            if b64 := item.get("b64_json"):
                png = base64.b64decode(b64)
                return f"{_safe_stem(clean_prompt, 'image')}.png", "image/png", png, f"Generated image via OpenAI for **{clean_prompt}**."
    if gemini_key:
        resp = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={gemini_key}",
            json={"instances": [{"prompt": clean_prompt[:1000]}], "parameters": {"sampleCount": 1}},
            timeout=60,
        )
        if resp.status_code == 200:
            preds = resp.json().get("predictions") or []
            if preds and (b64 := preds[0].get("bytesBase64Encoded")):
                png = base64.b64decode(b64)
                return f"{_safe_stem(clean_prompt, 'image')}.png", "image/png", png, f"Generated image via Gemini Imagen for **{clean_prompt}**."

    if local_visitor and not re.search(r"\bposter\b", clean_prompt, re.I):
        raise FileGenerationBlocked("Local AI images are off. See the local image setup guide, or request a text poster; no cloud request was made.")
    if not re.search(r"\bposter\b", clean_prompt, re.I) or openai_key or gemini_key:
        raise FileGenerationBlocked("Image generation unavailable. Configure a valid OpenAI Images or Gemini Imagen API key with image access.")
    if local_visitor:
        png = _local_poster_png(clean_prompt, summary or "Offline text poster, not an AI-generated scene.")
        return f"{_safe_stem(clean_prompt, 'poster')}.png", "image/png", png, "Created an offline text poster, not an AI-generated scene."
    png = _local_poster_png(clean_prompt, summary)
    mode_note = (
        f"AI image generation requires an OpenAI or Gemini key. Created a local text poster for **{clean_prompt}** "
        "(offline Pillow/Matplotlib studio; add a Gemini or OpenAI API key in Settings for cloud AI diffusion imagery)."
    )
    return f"{_safe_stem(clean_prompt, 'visual')}.png", "image/png", png, mode_note


def build_document(filename, text):
    """Create an artifact from editable plain text, CSV, JSON or slide headings."""
    suffix = Path(filename).suffix.lower()
    title = Path(filename).stem
    text = re.sub(r"^\x60{3}\w*\n|\n\x60{3}$", "", text.strip())
    if not text or len(text) > 100000:
        raise FileGenerationError("Enter 1–100,000 characters.")
    if suffix == ".pdf":
        return build_pdf_from_text(title, text, filename)
    if suffix == ".docx":
        return build_docx_from_text(title, text, filename)
    output = io.BytesIO()
    if suffix == ".xlsx":
        import openpyxl
        from openpyxl.styles import Font, PatternFill
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.freeze_panes = "A2"
        for r, row in enumerate(csv.reader(io.StringIO(text)), 1):
            if r > 5000 or len(row) > 120:
                raise FileGenerationError("Use up to 5,000 rows and 120 columns.")
            for col, item in enumerate(row, 1):
                value = item.strip()
                if re.fullmatch(r"-?\d+(\.\d+)?", value):
                    value = float(value)
                cell = sheet.cell(r, col, value)
                if cell.data_type == "f" and not re.fullmatch(
                    r"=(?:(?:SUM|AVERAGE|MIN|MAX|COUNT|ROUND)|[A-Z]{1,3}\d+|[\d.,(): +*/%-])+", value, re.I
                ):
                    cell.data_type = "s"
                if r == 1:
                    cell.font = Font(color="FFFFFF", bold=True)
                    cell.fill = PatternFill("solid", fgColor="12564F")
                dims = sheet.column_dimensions[cell.column_letter]
                dims.width = min(60, max(dims.width, len(item)+3))
        sheet.auto_filter.ref = sheet.dimensions
        workbook.save(output)
        openpyxl.load_workbook(io.BytesIO(output.getvalue())).close()
    elif suffix == ".pptx":
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        deck = Presentation()
        deck.slide_width = Inches(13.33)
        for section in re.split(r"(?m)^#{1,3} +|^---\s*$|\n\n+", text):
            lines = section.strip().splitlines()
            if not lines:
                continue
            heading = lines.pop(0)
            bullets = textwrap.wrap(heading[60:], 74)
            for line in lines:
                bullets.extend(textwrap.wrap(line.strip("-* "), 74))
            for offset in range(0, max(1, len(bullets)), 7):
                if len(deck.slides) >= 60:
                    raise FileGenerationError("Keep presentations under 60 slides.")
                slide = deck.slides.add_slide(deck.slide_layouts[1])
                slide.shapes.title.width = Inches(12)
                slide.shapes.title.text = heading[:60]
                title_font = slide.shapes.title.text_frame.paragraphs[0].font
                title_font.size = Pt(32)
                title_font.color.rgb = RGBColor(18, 86, 79)
                body = slide.placeholders[1]
                body.width = Inches(12)
                body.text = "\n".join(bullets[offset:offset+7])
                for para in body.text_frame.paragraphs:
                    para.font.size = Pt(20)
        if not deck.slides:
            raise FileGenerationError("Enter slide text.")
        deck.save(output)
        Presentation(io.BytesIO(output.getvalue()))
    else:
        if suffix == ".json":
            try:
                text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
            except ValueError as exc:
                raise FileGenerationError("Invalid JSON. Check the document and try again.") from exc
        if suffix not in {".csv", ".md", ".txt", ".json", ".html"}:
            raise FileGenerationError("Choose a supported format.")
        output.write(text.encode("utf-8"))
    mime = mimetypes.guess_type(filename)[0] or "text/plain"
    if suffix == ".html":
        mime = "text/plain"
    return filename, mime, output.getvalue()
