"""Transport only: a bounded public stop-to-transcribe request, with no audio storage."""
from pathlib import Path
import sys

# Import the already-audited fixed-host speech transport, never the private handler.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "oxygen-private-preview" / "hosted-pilot"))
from live_mic import SpeechQuotaError, transcribe as _speech

MIN_BODY = 9600
MAX_BODY = 1920000  # 60 seconds of 16 kHz mono signed PCM16LE.
MAX_DRAFT_BODY = 192000  # 6-second optional live preview.


def transcribe(body: bytes, key: str, *, draft=False, language="auto", speech=_speech) -> dict:
    if type(body) is not bytes or not MIN_BODY <= len(body) <= (MAX_DRAFT_BODY if draft else MAX_BODY) or len(body) % 2:
        raise ValueError("Invalid PCM length")
    if language not in ("auto","ar","en","es","fr","hi","ja","ta","te","zh"):
        language = "auto"
    result = speech(body, language, key)
    text = result.get("text") if isinstance(result, dict) else None
    if not isinstance(text, str) or not (1 <= len(text.strip()) <= 2000):
        raise RuntimeError("No speech recognized")
    if any(ord(c) < 32 and c not in "\r\n\t" or 0xD800 <= ord(c) <= 0xDFFF for c in text):
        raise RuntimeError("Invalid speech result")
    return {"text": text.strip()}
