"""Public-fixture-only adapter for Oxygen's Groq pilot. Never enable mic capture here."""
import hashlib, http.client, io, json, re, secrets, ssl, time, wave
from pathlib import Path

TA_SHA='8c9361e0a7c3cecb4dbcd7b0137eae487872fd6b01c9e06e02a99965a3ebf589'
HOST='api.groq.com'
ENDPOINT='/openai/v1/audio/transcriptions'
MODEL='whisper-large-v3'
MAX_RESPONSE=16384

def public_tamil(path):
    with Path(path).open('rb') as f:
        data=f.read(65537)
    if len(data)>65536 or hashlib.sha256(data).hexdigest()!=TA_SHA:
        raise ValueError('This pilot only accepts the pinned public Tamil fixture')
    with wave.open(io.BytesIO(data),'rb') as f:
        if (f.getnchannels(),f.getsampwidth(),f.getframerate(),f.getcomptype())!=(1,2,16000,'NONE'):
            raise ValueError('Unexpected public fixture format')
    return data

def multipart(wav,boundary,language='ta'):
    parts=[]
    fields=[('model',MODEL),('temperature','0'),('response_format','json')]
    if language is not None:
        fields.insert(1,('language',language))
    for key,value in fields:
        parts.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'.encode(),value.encode(),b'\r\n'))
    parts.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="sample.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode(),wav,f'\r\n--{boundary}--\r\n'.encode()))
    return b''.join(parts)

def transcribe_public_tamil(path,key,*,_connect=http.client.HTTPSConnection):
    wav=public_tamil(path)
    if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_\-]{20,200}',key):
        raise RuntimeError('Server requires a configured Groq pilot credential')
    boundary='oxygen-'+secrets.token_hex(16)
    body=multipart(wav,boundary)
    start=time.monotonic()
    con=_connect(HOST,443,timeout=10,context=ssl.create_default_context())
    try:
        con.request('POST',ENDPOINT,body,{'Authorization':'Bearer '+key,'Content-Type':f'multipart/form-data; boundary={boundary}','Accept':'application/json'})
        r=con.getresponse()
        if r.status!=200:
            raise RuntimeError(f'Groq sample failed (HTTP {r.status})')
        if r.getheader('content-type','').split(';',1)[0].strip().lower()!='application/json':
            raise RuntimeError('Unexpected Groq response type')
        raw=r.read(MAX_RESPONSE+1)
        if len(raw)>MAX_RESPONSE:
            raise RuntimeError('Groq sample response exceeded limit')
        row=json.loads(raw)
        value=row.get('text') if isinstance(row,dict) else None
        if not isinstance(value,str) or not 0<len(value.strip())<=512:
            raise RuntimeError('Groq sample returned no usable text')
        return {'model':MODEL,'language':'ta','text':value.strip(),'elapsed_ms':round((time.monotonic()-start)*1000),'mode':'public-fixture-final-only'}
    finally:
        con.close()
