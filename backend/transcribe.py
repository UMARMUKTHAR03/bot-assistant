"""Local adapters for microphone transcription."""

import importlib.util
import os
import re
import sys
import io
import subprocess
import wave
from array import array
from concurrent.futures import ThreadPoolExecutor
from math import sqrt
from threading import BoundedSemaphore, Condition
from time import monotonic


SAMPLE_RATE = 16_000
MAX_SECONDS = 60
MAX_AUDIO_BYTES = 44 + SAMPLE_RATE * 2 * MAX_SECONDS
PREVIEW_SECONDS = 8
PREVIEW_TIMEOUT = 12
MAX_PREVIEW_BYTES = 44 + SAMPLE_RATE * 2 * PREVIEW_SECONDS
MIN_SIGNAL_PEAK = 64 / 32768
TEST_TRANSCRIPT = "This is a simulated transcription."


class TranscriptionError(Exception):
    pass


class TranscriptionCancelled(Exception):
    pass


class PreviewUnavailable(Exception):
    pass


class TranscriptionJobs:
    def __init__(self, adapter):
        self.adapter = adapter
        self.condition = Condition()
        self.preview_running = False
        self.finals = 0

    def transcribe(self, audio, disconnected, *, preview, language=""):
        if language not in ("en", "ta", "hi", "es", "fr", "de"):
            language = ""
        if preview:
            return self._preview(audio, disconnected, language)

        with self.condition:
            self.finals += 1
        try:
            with self.condition:
                while self.preview_running:
                    if disconnected():
                        raise TranscriptionCancelled
                    self.condition.wait(0.2)
            return self.adapter.transcribe(audio, disconnected, language=language) if language else self.adapter.transcribe(audio, disconnected)
        finally:
            with self.condition:
                self.finals -= 1

    def _preview(self, audio, disconnected, language):
        with self.condition:
            if self.preview_running or self.finals:
                raise PreviewUnavailable("preview-skipped")
            self.preview_running = True
        deadline = monotonic() + PREVIEW_TIMEOUT

        def cancelled():
            with self.condition:
                return self.finals > 0 or monotonic() >= deadline or disconnected()

        try:
            text = self.adapter.transcribe(audio, cancelled, language=language) if language else self.adapter.transcribe(audio, cancelled)
            if cancelled():
                raise TranscriptionCancelled
            return text
        except TranscriptionCancelled:
            if disconnected():
                raise
            outcome = "preview-slow" if monotonic() >= deadline else "preview-skipped"
            raise PreviewUnavailable(outcome) from None
        finally:
            with self.condition:
                self.preview_running = False
                self.condition.notify_all()


def validate_audio(audio):
    with wave.open(io.BytesIO(audio), "rb") as wav:
        frames = wav.getnframes()
        if (
            (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, SAMPLE_RATE)
            or not 0 < frames <= SAMPLE_RATE * MAX_SECONDS
        ):
            raise ValueError("Invalid microphone audio.")
        pcm = wav.readframes(frames)
    if len(pcm) != frames * 2:
        raise ValueError("Incomplete microphone audio.")
    samples = array("h", pcm)
    low, high = min(samples), max(samples)
    return {
        "duration": frames / SAMPLE_RATE,
        "peak": max(-low, high) / 32768,
        "rms": sqrt(sum(sample * sample for sample in samples) / frames) / 32768,
    }


class WhisperAdapter:
    def __init__(self, executable, model):
        self.executable = executable
        self.model = model

    # Inference is CPU and memory intensive. Bound the number of concurrent
    # processes across accounts and cancel promptly even while queued.
    _slots = BoundedSemaphore(max(1, min(4, int(os.getenv("WHISPER_CONCURRENCY", "1")))))

    def _backend(self):
        if os.environ.get("TRANSCRIPTION_PROVIDER") == "openai":
            return "openai" if os.environ.get("TRANSCRIPTION_API_KEY") else None
        if self.model.is_file():
            if self.executable.is_file():
                return "cli"
            if importlib.util.find_spec("pywhispercpp"):
                return "python"
        return None

    def status(self):
        backend = self._backend()
        if not backend:
            return {
                "ready": False,
                "message": "Configure multilingual Whisper with pywhispercpp or whisper-cli and a model file, or configure cloud transcription.",
            }
        cloud = backend == "openai"
        return {
            "ready": True,
            "cloud": cloud,
            "message": "Audio goes to OpenAI for transcription." if cloud else "Dictate with Whisper on this server.",
        }

    def transcribe(self, audio, cancelled, *, language=""):
        while not self._slots.acquire(timeout=0.2):
            if cancelled():
                raise TranscriptionCancelled
        try:
            return self._run(audio, cancelled, language)
        finally:
            self._slots.release()

    def _run(self, audio, cancelled, language):
        if cancelled():
            raise TranscriptionCancelled
        backend = self._backend()
        if not backend:
            raise TranscriptionError(self.status()["message"])
        if backend == "cli":
            command = [
                str(self.executable), "-m", str(self.model), "-f", "-",
                "-of", "mic-transcript", "-l", language or "auto", "-nt", "-np", "-ng",
                "-bs", "2", "-bo", "2", "-t", "4",
            ]
        else:
            # A disposable worker isolates native model state and permits
            # cancellation even during a blocking network read or model load.
            command = [sys.executable, __file__, backend, str(self.model), language]
        try:
            with subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process, ThreadPoolExecutor(max_workers=1) as worker:
                result = worker.submit(process.communicate, audio)
                deadline = monotonic() + 120
                try:
                    while not cancelled():
                        remaining = deadline - monotonic()
                        if remaining <= 0:
                            raise TranscriptionError("Transcription timed out. Try a shorter recording.")
                        try:
                            output, diagnostics = result.result(timeout=min(0.2, remaining))
                            break
                        except TimeoutError:
                            continue
                    else:
                        raise TranscriptionCancelled
                finally:
                    if process.poll() is None:
                        process.kill()
                if process.returncode != 0:
                    raise TranscriptionError(
                        "Cloud transcription failed. Check the API key and connection." if backend == "openai" else
                        f"Whisper failed (exit {process.returncode}). Check the executable, dependencies, and model."
                    )
        except OSError as exc:
            raise TranscriptionError("Could not run whisper.cpp. Check the installation.") from exc
        if b"error:" in diagnostics.lower():
            raise TranscriptionError("Local Whisper reported an audio decoding error.")
        try:
            text = " ".join(output.decode("utf-8").split())
        except UnicodeError as exc:
            raise TranscriptionError("Local Whisper returned unreadable text.") from exc
        if text == "[BLANK_AUDIO]" or re.search(r"(.{1,32})\1{9,}", text):
            return ""
        return text


class TestTranscriptionAdapter:
    def status(self):
        return {
            "ready": True,
            "test": True,
            "message": "Click Dictate to record a simulated transcript.",
        }

    def transcribe(self, audio, cancelled, *, language=""):
        if cancelled():
            raise TranscriptionCancelled
        return TEST_TRANSCRIPT

def _worker():
    language = sys.argv[3]
    audio = sys.stdin.buffer.read(MAX_AUDIO_BYTES + 1)
    validate_audio(audio)
    if sys.argv[1] == "openai":
        import httpx
        response = httpx.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": "Bearer " + os.environ["TRANSCRIPTION_API_KEY"]},
            data={"model": os.getenv("TRANSCRIPTION_MODEL", "whisper-1"), **({"language": language} if language else {})},
            files={"file": ("voice.wav", audio, "audio/wav")},
            timeout=60,
        )
        response.raise_for_status()
        text = response.json()["text"]
    else:
        import numpy as np
        from pywhispercpp.model import Model

        with wave.open(io.BytesIO(audio), "rb") as wav:
            samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype(np.float32) / 32768
        # Avoid encoding 30 seconds of padding for a brief utterance.
        context = min(1500, max(320, int(len(samples) / SAMPLE_RATE * 50) + 128))
        # A short vocabulary hint helps the tiny English decoder distinguish current
        # topics from similar-sounding words. Never include private conversation data.
        options = {}
        if language == "en" and "tiny" in os.path.basename(sys.argv[2]).casefold():
            options["initial_prompt"] = (
                "Questions about science, technology, business, health, travel, weather, sports and the latest news."
            )
        model = Model(sys.argv[2], language=language or "auto", no_context=True, n_threads=2, **options,
                      audio_ctx=context, print_progress=False, print_realtime=False,
                      no_timestamps=True, temperature_inc=0.0)
        text = " ".join(segment.text for segment in model.transcribe(samples)).strip()
        if options and text.casefold() == options["initial_prompt"].casefold():
            text = ""
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    _worker()
