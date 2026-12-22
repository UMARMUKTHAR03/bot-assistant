"""Real, stateless, bounded local parser for guest files: TXT, MD, CSV, JSON, PDF.
No disk retention, no logging of file contents, no execution, no external calls.
"""
import csv
import io
import json
import re
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

from guest_features import (
    ALLOWED_FILE_EXTENSIONS,
    GuestFeatureError,
    MAX_FILE_BYTES,
    validate_file_upload_meta,
)

MAX_EXTRACTED_CHARS = 12_000
MAX_PDF_PAGES = 10
MAX_CSV_ROWS = 200
MAX_JSON_DEPTH = 12
PDF_TIMEOUT = 12
MIME_BY_EXTENSION = {".txt": {"text/plain"}, ".md": {"text/plain", "text/markdown"}, ".csv": {"text/plain", "text/csv"}, ".json": {"text/plain", "application/json"}, ".pdf": {"application/pdf"}}
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean_text(text: str) -> tuple[str, bool]:
    cleaned = _CTRL_RE.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
    truncated = len(cleaned) > MAX_EXTRACTED_CHARS
    if truncated:
        cleaned = cleaned[:MAX_EXTRACTED_CHARS]
    return cleaned, truncated


def _decode_utf8(raw: bytes) -> str:
    if b"\x00" in raw:
        raise GuestFeatureError("File appears to contain binary NUL bytes.", 400)
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise GuestFeatureError("Text file must be valid UTF-8.", 400) from exc


def _check_json_depth(node, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        raise GuestFeatureError("JSON nesting depth exceeds guest limit.", 400)
    if isinstance(node, dict):
        for v in node.values():
            _check_json_depth(v, depth + 1)
    elif isinstance(node, list):
        for v in node:
            _check_json_depth(v, depth + 1)


def _parse_pdf_internal(raw: bytes) -> tuple[str, dict]:
    if not raw.startswith(b"%PDF-"):
        raise GuestFeatureError("Invalid PDF header.", 400)
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise GuestFeatureError("PDF parser dependency (pypdf) is unavailable.", 503) from exc
    try:
        reader = PdfReader(io.BytesIO(raw), strict=False)
        if getattr(reader, "is_encrypted", False):
            raise GuestFeatureError("Encrypted PDFs are not supported in guest preview.", 400)
        total_pages = len(reader.pages)
        if total_pages == 0:
            raise GuestFeatureError("PDF contains no readable pages.", 400)
        pages_to_read = min(total_pages, MAX_PDF_PAGES)
        chunks = []
        used = 0
        truncated = total_pages > MAX_PDF_PAGES
        pages_read = 0
        for idx in range(pages_to_read):
            pages_read += 1
            page_text = reader.pages[idx].extract_text() or ""
            page_text = _CTRL_RE.sub("", page_text)
            remaining = MAX_EXTRACTED_CHARS - used - (2 if chunks else 0)
            if len(page_text) > remaining:
                chunks.append(page_text[: max(0, remaining)])
                truncated = True
                break
            chunks.append(page_text)
            used += len(page_text) + (2 if len(chunks) > 1 else 0)
        text = "\n\n".join(chunks).strip()
        if not text:
            raise GuestFeatureError("No extractable text found in PDF.", 400)
        return text, {"pagesTotal": total_pages, "pagesRead": pages_read, "truncated": truncated}
    except GuestFeatureError:
        raise
    except Exception as exc:
        raise GuestFeatureError("Could not parse PDF document.", 400) from exc


def _pdf_worker():
    # POSIX production worker: no guest data on disk and no inherited provider credentials.
    import resource
    import logging
    resource.setrlimit(resource.RLIMIT_AS, (384 * 1024 * 1024, 384 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    logging.disable(logging.CRITICAL)
    raw = sys.stdin.buffer.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        return 1
    try:
        text, meta = _parse_pdf_internal(raw)
        print(json.dumps({"text": text, "meta": meta}, ensure_ascii=True))
    except GuestFeatureError as exc:
        print(json.dumps({"error": str(exc), "status": exc.status}))
    return 0


def _parse_pdf(raw: bytes):
    if not raw.startswith(b"%PDF-"):
        raise GuestFeatureError("Invalid PDF header.", 400)
    if os.name != "posix":
        raise GuestFeatureError("Bounded PDF parser unavailable on this host.", 503)
    try:
        proc = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--pdf-worker"],
            input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=PDF_TIMEOUT,
            env={"PATH": os.defpath, "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8"},
            check=False)
        if proc.returncode or len(proc.stdout) > MAX_EXTRACTED_CHARS * 12 + 512:
            raise GuestFeatureError("PDF exceeds processing limits or could not be parsed.", 400)
        result = json.loads(proc.stdout)
        if "error" in result:
            raise GuestFeatureError(result["error"], result["status"])
        return result["text"], result["meta"]
    except GuestFeatureError:
        raise
    except subprocess.TimeoutExpired:
        raise GuestFeatureError("PDF exceeded processing time limit.", 400) from None
    except (OSError, ValueError, KeyError):
        raise GuestFeatureError("Could not parse PDF document.", 400) from None


def _unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON key")
        obj[key] = value
    return obj


def _invalid_json_constant(_):
    raise ValueError("Invalid JSON constant")


def parse_guest_file(filename: str, mime_type: str, raw: bytes) -> dict:
    """Validate and parse uploaded bytes strictly in memory."""
    if not isinstance(raw, (bytes, bytearray)):
        raise GuestFeatureError("Invalid file body.", 400)
    raw = bytes(raw)
    if len(raw) == 0:
        raise GuestFeatureError("File is empty.", 400)
    if len(raw) > MAX_FILE_BYTES:
        raise GuestFeatureError("File exceeds the 2 MB guest limit.", 413)
    try:
        clean_name = unquote(filename or "", errors="strict").strip()
    except UnicodeError:
        raise GuestFeatureError("Invalid filename.", 400) from None
    meta = validate_file_upload_meta(clean_name, (mime_type or "").split(";")[0].strip().lower(), len(raw))
    ext = meta["extension"]
    if ext not in ALLOWED_FILE_EXTENSIONS:
        raise GuestFeatureError("Unsupported file type.", 415)

    if meta["mimeType"] not in MIME_BY_EXTENSION[ext] | {"application/octet-stream"}:
        raise GuestFeatureError("File MIME does not match extension.", 415)
    extra = {}
    if ext in (".txt", ".md"):
        text, truncated = _clean_text(_decode_utf8(raw))
        extra["truncated"] = truncated
    elif ext == ".csv":
        decoded = _decode_utf8(raw)
        rows = []
        truncated = False
        try:
            reader = csv.reader(io.StringIO(decoded), strict=True)
            for i, row in enumerate(reader):
                if i >= MAX_CSV_ROWS:
                    truncated = True
                    break
                rows.append(", ".join(cell.strip() for cell in row))
        except csv.Error as exc:
            raise GuestFeatureError("Malformed CSV file.", 400) from exc
        text, char_trunc = _clean_text("\n".join(rows))
        extra.update({"rowsRead": len(rows), "truncated": truncated or char_trunc})
    elif ext == ".json":
        decoded = _decode_utf8(raw)
        try:
            parsed = json.loads(decoded, object_pairs_hook=_unique_pairs, parse_constant=_invalid_json_constant)
        except (ValueError, RecursionError) as exc:
            raise GuestFeatureError("Malformed JSON file.", 400) from exc
        _check_json_depth(parsed)
        try:
            pretty = json.dumps(parsed, ensure_ascii=False, indent=2, allow_nan=False)
            pretty.encode("utf-8", errors="strict")
        except (ValueError, UnicodeError):
            raise GuestFeatureError("Malformed JSON file.", 400) from None
        text, truncated = _clean_text(pretty)
        extra["truncated"] = truncated
    elif ext == ".pdf":
        text, pdf_meta = _parse_pdf(raw)
        extra.update(pdf_meta)
    else:
        raise GuestFeatureError("Unsupported file type.", 415)

    return {
        "name": meta["name"],
        "extension": ext,
        "sizeBytes": meta["sizeBytes"],
        "charCount": len(text),
        "text": text,
        **extra,
    }

if __name__ == "__main__" and sys.argv[1:] == ["--pdf-worker"]:
    raise SystemExit(_pdf_worker())
