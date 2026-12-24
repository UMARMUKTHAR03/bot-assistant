"""Authenticated opt-in shared speech uses actual guest quotas; no provider network."""
import io
import sys
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from backend.accounts import workspace_context
from tests import test_accounts as fixture
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"guest/public-text-backend"))
from guest_api import GuestAPI
from public_mic import SpeechQuotaError

def wav(seconds=1):
    raw=io.BytesIO()
    with wave.open(raw,"wb") as reader:
        reader.setparams((1,2,16000,0,"NONE","not compressed"))
        reader.writeframes(b"\x10\x10"*int(16000*seconds))
    return raw.getvalue()

class WorkspaceSharedSpeechTests(unittest.TestCase):
    setUp=fixture.HostedTests.setUp
    client=fixture.HostedTests.client
    signup=fixture.HostedTests.signup

    def configure(self,enabled=True):
        self.signup(self.a,"SpeechA");self.signup(self.b,"SpeechB")
        self.calls=[];self.mode="success"
        def speech(raw,preview,language="auto"):
            self.calls.append((len(raw),preview,language))
            if self.mode=="quota":raise SpeechQuotaError()
            if self.mode=="failure":raise RuntimeError("secret upstream diagnostic")
            return {"text":"தமிழ் வணக்கம்" if language=="ta" else "English draft"}
        guest=GuestAPI(self.origin,mic=(9600,1920000,192000,speech),draft_enabled=True,
            workspace_dictation=enabled,local_test=True)
        self.server.oxygen_unified=SimpleNamespace(handle=guest.handle,guest_api=guest)
        for client in (self.a,self.b):
            client.headers["X-Oxygen-Workspace-Context"]=workspace_context(client.cookies.get("bot_session"))
        return guest

    def send(self,c,preview=False,header="groq-free-v1",language="ta",audio=None,**extra):
        headers={"Content-Type":"audio/wav","X-Speech-Language":language,
                 **({"X-Workspace-Dictation":header} if header is not None else {}),**extra}
        return c.post("/api/transcribe"+("/preview" if preview else ""),headers=headers,
                      content=audio if audio is not None else wav())

    def test_auth_origin_optional_consent_and_shared_limits(self):
        g=self.configure();self.assertTrue(self.a.get("/api/mic").json()["sharedFreeDictation"])
        anon=self.client()
        self.assertEqual(self.send(anon).status_code,401)
        self.assertEqual(self.send(self.a,header="fake").status_code,403)
        self.assertEqual(self.send(self.a,Origin="https://evil.example").status_code,403)
        self.assertEqual(self.send(self.a,**{"X-Oxygen-Workspace-Context":self.b.headers["X-Oxygen-Workspace-Context"]}).status_code,401)
        missing=self.client();missing.cookies.update(self.a.cookies)
        self.assertEqual(self.send(missing).status_code,403)
        self.assertEqual(self.send(self.a,preview=True,audio=wav(7)).status_code,413)
        self.assertEqual(self.calls,[])
        # Without consent marker previous workspace local transcriber is used.
        self.send(self.a,header=None).raise_for_status()
        self.assertEqual(self.calls,[])
        clock=[1000.]
        g.state.draft_quota.now=g.state.mic_quota.now=lambda:clock[0]
        self.assertEqual(self.send(self.a,preview=True).json()["text"],"தமிழ் வணக்கம்")
        self.assertEqual(self.send(self.a,language="en").json()["text"],"English draft")
        self.a.post("/v1/mic",headers={"Content-Type":"application/octet-stream"},
            content=b"\x10\x10"*16000).raise_for_status()
        self.send(self.b).raise_for_status();self.send(self.b).raise_for_status()
        r=self.send(self.a)
        self.assertEqual(r.status_code,429);self.assertGreater(r.json()["retryAfter"],0)
        self.assertEqual(len(g.state.mic_quota.events),4)
        self.assertEqual(len(g.state.draft_quota.events),1)
        self.assertEqual(len(self.calls),5)
        # Draft quotas independent but still shared with anonymous/guest requests.
        for _ in range(5):self.a.post("/v1/mic/preview",headers={"Content-Type":"application/octet-stream"},
                content=b"\x10\x10"*16000).raise_for_status()
        self.assertEqual(self.send(self.b,preview=True).status_code,429)
        self.assertEqual(len(g.state.draft_quota.events),6)

    def test_error_redaction_and_no_fallback(self):
        g=self.configure()
        self.mode="quota";r=self.send(self.a);self.assertEqual(r.status_code,429)
        self.assertEqual(r.json()["retryAfter"],60)
        self.mode="failure";r=self.send(self.b,preview=True);self.assertEqual(r.status_code,503)
        self.assertNotIn("secret",r.text)
        self.assertIn("No automatic fallback",r.text)
        self.assertEqual(len(self.calls),2)

    def test_review_flag_disabled(self):
        self.configure(enabled=False)
        self.assertFalse(self.a.get("/api/mic").json()["sharedFreeDictation"])
        self.assertEqual(self.send(self.a).status_code,403)
        self.assertEqual(self.calls,[])
