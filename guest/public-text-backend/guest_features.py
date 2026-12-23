"""Isolated, disabled-by-default guest feature validators & adapter contracts (Tasks 5-8).
No authentication, Firebase, database, or live external provider calls live here.
All real providers must be explicitly wired and approved before production use.
"""
from urllib.parse import urlsplit
import base64
import re

ALLOWED_FILE_EXTENSIONS = frozenset({".txt", ".md", ".csv", ".json", ".pdf"})
ALLOWED_FILE_MIMES = frozenset({
    "text/plain", "text/markdown", "text/csv", "application/json", "application/pdf", "application/octet-stream",
})
MAX_FILE_BYTES = 2 * 1024 * 1024  # 2 MB guest cap
MAX_PROMPT_LEN = 1000
MAX_QUERY_LEN = 300
MAX_SOURCES = 8
MAX_GENERATED_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/webp"})
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\- ]{0,119}$")


class GuestFeatureError(ValueError):
    def __init__(self, message: str, status: int = 400, *, reason=None, retry_after=None):
        super().__init__(message)
        self.status = status
        self.reason = reason
        # Retry-After may also be a date or a malformed upstream value. Never
        # guess when capacity will return or reflect arbitrary provider headers.
        self.retry_after = (int(retry_after) if isinstance(retry_after, str)
                            and re.fullmatch(r"[0-9]{1,5}", retry_after)
                            and 0 < int(retry_after) <= 86400 else None)


def _validate_https_url(url: str) -> str:
    if not isinstance(url, str) or len(url) > 2048:
        raise GuestFeatureError("Invalid source URL.")
    try:
        parsed = urlsplit(url.strip())
        _ = parsed.port
    except ValueError:
        raise GuestFeatureError("Invalid source URL.") from None
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise GuestFeatureError("Only valid HTTPS source URLs are allowed.")
    return url.strip()


def validate_image_request(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise GuestFeatureError("Invalid image request.")
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not (1 <= len(prompt.strip()) <= MAX_PROMPT_LEN):
        raise GuestFeatureError(f"Enter an image description between 1 and {MAX_PROMPT_LEN} characters.")
    ratio = payload.get("aspectRatio", "auto")
    if ratio not in ("auto", "square", "portrait", "landscape"):
        raise GuestFeatureError("Invalid aspect ratio.")
    return {"prompt": prompt.strip(), "aspectRatio": ratio}


def validate_image_response(response: dict) -> dict:
    if not isinstance(response, dict):
        raise GuestFeatureError("Invalid image response from provider.", 502)
    mime = response.get("mimeType")
    data_b64 = response.get("dataBase64")
    if mime not in ALLOWED_IMAGE_MIMES or not isinstance(data_b64, str) or not data_b64 or len(data_b64) > ((MAX_GENERATED_IMAGE_BYTES + 2) // 3) * 4:
        raise GuestFeatureError("Unsupported or missing generated image data.", 502)
    try:
        raw = base64.b64decode(data_b64, validate=True)
    except (ValueError, TypeError) as exc:
        raise GuestFeatureError("Corrupt generated image payload.", 502) from exc
    if not raw or len(raw) > MAX_GENERATED_IMAGE_BYTES:
        raise GuestFeatureError("Generated image exceeds allowed size.", 502)
    return {
        "mimeType": mime,
        "dataBase64": data_b64,
        "bytes": len(raw),
        "isFixture": bool(response.get("isFixture", False)),
    }


def validate_file_upload_meta(filename: str, mime_type: str, size_bytes: int) -> dict:
    if not isinstance(filename, str) or not SAFE_FILENAME_RE.fullmatch(filename.strip()):
        raise GuestFeatureError("Invalid filename.")
    clean = filename.strip()
    if ".." in clean or "/" in clean or "\\" in clean:
        raise GuestFeatureError("Invalid filename.")
    dot = clean.rfind(".")
    ext = clean[dot:].lower() if dot >= 0 else ""
    if ext not in ALLOWED_FILE_EXTENSIONS:
        raise GuestFeatureError(f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_FILE_EXTENSIONS))}.")
    if mime_type and mime_type not in ALLOWED_FILE_MIMES:
        raise GuestFeatureError("Unsupported file MIME type.")
    if not isinstance(size_bytes, int) or size_bytes <= 0 or size_bytes > MAX_FILE_BYTES:
        raise GuestFeatureError("File must be between 1 byte and 2 MB.")
    return {"name": clean, "extension": ext, "mimeType": mime_type or "application/octet-stream", "sizeBytes": size_bytes}


def validate_search_query(payload: dict) -> str:
    if not isinstance(payload, dict):
        raise GuestFeatureError("Invalid search request.")
    q = payload.get("query")
    if not isinstance(q, str) or not (1 <= len(q.strip()) <= MAX_QUERY_LEN):
        raise GuestFeatureError(f"Enter a search query between 1 and {MAX_QUERY_LEN} characters.")
    return q.strip()


def validate_sources(items) -> list:
    if not isinstance(items, list):
        raise GuestFeatureError("Invalid sources list.", 502)
    out = []
    for item in items[:MAX_SOURCES]:
        if not isinstance(item, dict):
            raise GuestFeatureError("Invalid source item.", 502)
        title = item.get("title")
        snippet = item.get("snippet", "")
        if not isinstance(title, str) or not (1 <= len(title.strip()) <= 200):
            raise GuestFeatureError("Invalid source title.", 502)
        if not isinstance(snippet, str) or len(snippet) > 500:
            raise GuestFeatureError("Invalid source snippet.", 502)
        url = _validate_https_url(item.get("url", ""))
        out.append({"title": title.strip(), "url": url, "snippet": snippet.strip()})
    return out


class DisabledGuestFeatures:
    """Default safe adapter: reports unavailable cleanly with no fabricated output."""
    enabled = False

    def generate_image(self, payload: dict) -> dict:
        validate_image_request(payload)
        raise GuestFeatureError("Image generation is not configured in this guest preview.", 503)

    def process_file(self, filename: str, mime_type: str, size_bytes: int) -> dict:
        validate_file_upload_meta(filename, mime_type, size_bytes)
        raise GuestFeatureError("File processing is not configured in this guest preview.", 503)

    def search(self, payload: dict) -> dict:
        validate_search_query(payload)
        raise GuestFeatureError("Web search is not configured in this guest preview.", 503)

    def deep_research(self, payload: dict) -> dict:
        validate_search_query(payload)
        raise GuestFeatureError("Deep research is not configured in this guest preview.", 503)
