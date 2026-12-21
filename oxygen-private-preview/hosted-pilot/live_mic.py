"""Bounded, explicitly enabled stop-and-transcribe mic pilot; no disk audio."""
import http.client
import io
import json
import re
import secrets
import ssl
import wave
from sample_mic import HOST, ENDPOINT, MODEL, MAX_RESPONSE, multipart

MAX_PCM = 160000  # five seconds of mono PCM16 at 16 kHz
EXTENDED_SECONDS = 60
MAX_EXTENDED_PCM = 32000 * EXTENDED_SECONDS
MAX_INTERIM_PCM = 384000
MAX_INTERIM_REQUESTS = 7
MIN_PCM = 9600    # at least 300 ms
LANGUAGES = frozenset(("auto","ar","en","es","fr","hi","ja","ta","te","zh"))

def wav_for_pcm(pcm,limit=MAX_PCM):
    if type(pcm) is not bytes or not MIN_PCM <= len(pcm) <= limit <= MAX_EXTENDED_PCM or len(pcm) % 2:
        raise ValueError("The recording is outside its audio limit.")
    buf=io.BytesIO()
    with wave.open(buf,"wb") as wav:
        wav.setparams((1,2,16000,0,"NONE","not compressed"))
        wav.writeframes(pcm)
    return buf.getvalue()

class SpeechQuotaError(RuntimeError):
    """The fixed speech provider is throttling requests."""


def transcribe(pcm,language,key,*,_connect=http.client.HTTPSConnection):
    if language not in LANGUAGES or not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,200}",key):
        raise ValueError("Invalid microphone test configuration.")
    boundary="oxygen-"+secrets.token_hex(16)
    data=multipart(wav_for_pcm(pcm,MAX_EXTENDED_PCM),boundary,None if language=="auto" else language)
    with _connection(_connect(HOST,443,timeout=12,context=ssl.create_default_context())) as con:
        con.request("POST",ENDPOINT,data,{"Authorization":"Bearer "+key,
                    "Content-Type":f"multipart/form-data; boundary={boundary}","Accept":"application/json"})
        response=con.getresponse()
        if response.status == 429:
            raise SpeechQuotaError("The speech provider limit was reached.")
        if response.status != 200 or response.getheader("content-type","").split(";",1)[0].lower().strip() != "application/json":
            raise RuntimeError("The speech provider did not complete the recording.")
        raw=response.read(MAX_RESPONSE+1)
        if len(raw)>MAX_RESPONSE:
            raise RuntimeError("The speech result was too large.")
        obj=json.loads(raw)
        text=obj.get("text") if isinstance(obj,dict) else None
        if not isinstance(text,str) or not 0 < len(text.strip()) <= 2000:
            raise RuntimeError("No speech was recognized.")
    return {"model":MODEL,"language":language,"text":text.strip(),"mode":"mic-final"}

from contextlib import contextmanager

@contextmanager
def _connection(con):
    try:
        yield con
    finally:
        con.close()
