"""Local adapters for microphone transcription."""

import io
import subprocess
import wave
from array import array
from concurrent.futures import ThreadPoolExecutor
from math import sqrt
from time import monotonic


SAMPLE_RATE = 16_000
MAX_SECONDS = 60
MAX_AUDIO_BYTES = 44 + SAMPLE_RATE * 2 * MAX_SECONDS
MIN_SIGNAL_PEAK = 64 / 32768
TEST_TRANSCRIPT = "This is a simulated transcription."


class TranscriptionError(Exception):
    pass


class TranscriptionCancelled(Exception):
    pass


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

    def status(self):
        if not self.executable.is_file() or not self.model.is_file():
            return {
                "ready": False,
                "message": "Mic setup needed. Configure whisper-cli.exe and a multilingual ggml-base.bin using the README.",
            }
        return {"ready": True, "message": "Click Mic to record, then click Stop to transcribe locally."}

    def transcribe(self, audio, cancelled):
        if cancelled():
            raise TranscriptionCancelled
        # When stdin supplies the WAV, the default "-" output name suppresses the
        # transcript on stdout. A prefix restores it without enabling file output.
        command = [
            str(self.executable), "-m", str(self.model), "-f", "-",
            "-of", "mic-transcript", "-l", "auto", "-nt", "-np", "-ng",
        ]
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
                            raise TranscriptionError("Local transcription timed out. Try a shorter recording.")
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
                        f"Local Whisper failed (exit {process.returncode}). Check the executable, DLLs, and model."
                    )
        except OSError as exc:
            raise TranscriptionError("Could not run whisper.cpp. Check the Windows executable and its DLLs.") from exc
        if b"error:" in diagnostics.lower():
            raise TranscriptionError("Local Whisper reported an audio decoding error.")
        try:
            text = " ".join(output.decode("utf-8").split())
        except UnicodeError as exc:
            raise TranscriptionError("Local Whisper returned unreadable text.") from exc
        return "" if text == "[BLANK_AUDIO]" else text


class TestTranscriptionAdapter:
    def status(self):
        return {
            "ready": True,
            "test": True,
            "message": "Click Mic to record, then click Stop for a simulated transcript.",
        }

    def transcribe(self, audio, cancelled):
        if cancelled():
            raise TranscriptionCancelled
        return TEST_TRANSCRIPT
