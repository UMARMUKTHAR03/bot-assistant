"""Hybrid server-side text-to-speech for calls and audio playback on PC & mobile."""

import asyncio
import importlib.util
import os
import subprocess
import sys
import re
import tempfile

from pathlib import Path

import httpx

from backend.files_gen import (
    FileGenerationBlocked,
    FileGenerationError,
    _PS_TTS_WAV,
    _run_ps,
    detect_speech_language,
    installed_tts_languages,
)


_EDGE_VOICES = {
    "en": "en-US-JennyNeural",
    "ta": "ta-IN-PallaviNeural",
    "hi": "hi-IN-SwaraNeural",
    "es": "es-ES-ElviraNeural",
    "fr": "fr-FR-DeniseNeural",
    "de": "de-DE-KatjaNeural",
    "ja": "ja-JP-NanamiNeural",
}


def has_edge_tts():
    return importlib.util.find_spec("edge_tts") is not None


def tts_capabilities(config=None):
    config = config or {}
    local_langs = _local_languages()
    openai_ready = bool(config.get("openai_api_key"))
    edge_ready = has_edge_tts()
    return {
        "localLanguages": sorted(local_langs),
        "edgeTtsInstalled": edge_ready,
        "openaiTtsReady": openai_ready,
        "mode": config.get("tts_mode", "auto"),
    }


def _clean_tts_text(text):
    text = re.sub(r"https?://\S+", "", text or "")
    text = re.sub(r"```[\s\S]*?```", " code snippet omitted. ", text)
    text = " ".join(re.sub(r"[`*_#>|]", " ", text).split())
    return text[:2500]


def _synthesize_edge_tts(clean_text, lang_code):
    import edge_tts

    voice = _EDGE_VOICES.get(lang_code, _EDGE_VOICES["en"])

    async def _run():
        communicate = edge_tts.Communicate(clean_text, voice)
        chunks = []
        async for msg in communicate.stream():
            if msg["type"] == "audio":
                chunks.append(msg["data"])
        return b"".join(chunks)

    data = asyncio.run(_run())
    if len(data) <= 128:
        raise FileGenerationError("Neural voice stream returned empty audio.")
    return "audio/mpeg", data, f"edge:{voice}"


def _synthesize_openai_tts(clean_text, config):
    api_key = config.get("openai_api_key") or ""
    base = (config.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
    voice = config.get("tts_voice")
    if not voice or voice == "auto":
        voice = "nova"
    resp = httpx.post(
        f"{base}/audio/speech",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"model": "tts-1", "input": clean_text, "voice": voice, "response_format": "mp3"},
        timeout=25.0,
    )
    if resp.status_code != 200 or len(resp.content) <= 128:
        raise FileGenerationBlocked(f"OpenAI TTS failed with HTTP {resp.status_code}.")
    return "audio/mpeg", resp.content, f"openai:{voice}"


def _local_languages():
    if os.name == "nt":
        return installed_tts_languages()
    if importlib.util.find_spec("espeakng_loader"):
        return {code: f"espeak-ng-{code}" for code in
                "en ta hi es fr de ja te kn ml bn gu pa ar ko zh ru".split()}
    return {}


def _synthesize_local_wav(clean_text, lang_code, lang_label):
    voices = _local_languages()
    if lang_code not in voices:
        installed = ", ".join(sorted(voices)) or "none"
        raise FileGenerationBlocked(
            f"No local {lang_label} voice is installed (installed: {installed})."
        )
    if os.name != "nt":
        try:
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("espeak_worker.py")), lang_code],
                                    input=clean_text.encode(), capture_output=True, timeout=20, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise FileGenerationBlocked(f"Local {lang_label} speech synthesis failed.") from exc
        if not result.stdout.startswith(b"RIFF") or len(result.stdout) <= 44:
            raise FileGenerationBlocked("Local speech synthesis returned empty audio.")
        return "audio/wav", result.stdout, f"local:{voices[lang_code]}"
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        txt_path = tmp / "tts.txt"
        wav_path = tmp / "tts.wav"
        txt_path.write_text(clean_text, encoding="utf-8")
        res = _run_ps(_PS_TTS_WAV, str(txt_path), str(wav_path), lang_code, timeout=25)
        if res.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size <= 44:
            raise FileGenerationBlocked("Local Windows speech synthesis failed.")
        return "audio/wav", wav_path.read_bytes(), f"local:{voices[lang_code]}"


def synthesize_speech(text, *, config=None):
    """Synthesize speech audio bytes cleanly (supports offline Windows WAV + optional neural/cloud MP3)."""
    config = config or {}
    clean = _clean_tts_text(text)
    if not clean:
        raise FileGenerationError("No speakable text provided.")
    lang_code, lang_label = detect_speech_language(clean)
    mode = config.get("tts_mode", "auto")

    if mode == "openai":
        if not config.get("openai_api_key"):
            raise FileGenerationBlocked("OpenAI TTS selected, but no OpenAI API key is configured.")
        return _synthesize_openai_tts(clean, config)

    if mode == "edge":
        return _synthesize_edge_tts(clean, lang_code)

    if mode == "auto" and lang_code not in _local_languages():
        if config.get("openai_api_key"):
            try:
                return _synthesize_openai_tts(clean, config)
            except Exception:
                pass
        if has_edge_tts() and config.get("allow_cloud_tts"):
            try:
                return _synthesize_edge_tts(clean, lang_code)
            except Exception:
                pass

    return _synthesize_local_wav(clean, lang_code, lang_label)
