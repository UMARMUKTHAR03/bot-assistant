"""Isolated Linux speech worker for tts_engine.py."""

import io
import sys
import wave


def _espeak_worker(code):
    """Run eSpeak NG synchronously in isolation. Its callback and voice are process-global."""
    import ctypes
    import espeakng_loader

    lib = espeakng_loader.load_library()
    rate = lib.espeak_Initialize(2, 0, espeakng_loader.get_data_path().encode(), 0x8000)
    voice = {"zh": "cmn", "en": "en-us"}.get(code, code)
    if rate <= 0 or lib.espeak_SetVoiceByName(voice.encode()) != 0:
        raise RuntimeError("Voice initialization failed")
    pcm = bytearray()

    @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p)
    def append_audio(data, count, events):
        if data and count > 0:
            pcm.extend(ctypes.string_at(data, count * 2))
        return 0

    lib.espeak_SetSynthCallback(append_audio)
    text = sys.stdin.buffer.read(10000)
    # UTF-8 plain text only. SSML and embedded phoneme parsing are disabled.
    if lib.espeak_Synth(text, ctypes.c_size_t(len(text) + 1), 0, 1, 0, 1, None, None):
        raise RuntimeError("Speech synthesis failed")
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(pcm)
    sys.stdout.buffer.write(out.getvalue())


if __name__ == "__main__":
    _espeak_worker(sys.argv[1])
