"""Real signed-in HTTP boundary, two disposable owners, model input captured; no live provider."""
from unittest import TestCase
from unittest.mock import patch
from tests import test_accounts
from app import Chat, STUDY_GUIDANCE
from backend.model import MockAdapter, HybridRouterAdapter


class Capture(MockAdapter):
    def __init__(self):
        super().__init__()
        self.last = None

    def reply(self, messages, **options):
        self.last = messages, options
        return super().reply(messages, **options)


class StudyMode(TestCase):
    setUp = test_accounts.HostedTests.setUp
    client = test_accounts.HostedTests.client
    signup = test_accounts.HostedTests.signup

    def send(self, who, tid, text, **more):
        return who.post("/api/chat",json={"threadId":tid, "message":text, **more})

    def change(self, who, tid, on):
        return who.post("/api/conversations",json={"action":"study","id":tid,"enabled":on})

    def test_general_conversation_scope_and_model_input(self):
        self.assertEqual(self.change(self.a,"made-up",True).status_code,401)
        self.signup(self.a,"StudentA")
        self.signup(self.b,"StudentB")
        self.a.get("/api/conversations")
        ws = next(iter(self.accounts.workspaces.values()))
        capture = Capture();ws.adapter=capture
        with patch.object(ws.browser,"evidence", side_effect=AssertionError("Study must not inspect the browser")):
            r = self.send(self.a,"__draft__","Create a PDF explaining fractions",studyMode=True)
            r.raise_for_status()
            cid=r.json()["threadId"]
            self.assertEqual(capture.last[0][-1]["content"],"Create a PDF explaining fractions")
            self.assertIn(STUDY_GUIDANCE, capture.last[1]["instructions"])
            self.assertFalse(r.json()["messages"][-1].get("files"))
            self.send(self.a,cid,"What does the denominator mean?").raise_for_status()
            self.assertIn(STUDY_GUIDANCE, capture.last[1]["instructions"])
            self.assertEqual(len(capture.last[0]),3)
        self.assertTrue(next(c for c in ws.state.list_conversations() if c["id"]==cid)["studyMode"])
        self.assertTrue(next(c for c in Chat(ws.database,Capture()).state.list_conversations() if c["id"]==cid)["studyMode"])
        self.assertEqual(self.change(self.b,cid,False).status_code,400)
        self.assertFalse(any(c["id"]==cid for c in self.b.get("/api/conversations").json()["conversations"]))
        self.assertEqual(self.send(self.a,cid,"stale mode",studyMode=False).status_code,409)
        self.change(self.a,cid,False).raise_for_status()
        self.send(self.a,cid,"Plain turn").raise_for_status()
        self.assertNotIn(STUDY_GUIDANCE,capture.last[1]["instructions"])
        other=self.send(self.a,"__draft__","Unrelated").json()["threadId"]
        self.assertNotIn(STUDY_GUIDANCE,capture.last[1]["instructions"])
        self.assertNotEqual(cid,other)
        self.assertEqual(self.change(self.a,"dot",True).status_code,400)
        self.assertEqual(self.change(self.a,cid,"yes").status_code,400)
        self.assertEqual(self.send(self.a,cid,"bad",studyMode="yes").status_code,400)
        self.change(self.a,cid,True).raise_for_status()
        ws.state.update_conversation_meta(cid,locked=True)
        self.assertEqual(self.change(self.a,cid,False).status_code,400)
        self.assertEqual(self.send(self.a,cid,"no read").status_code,409)
        ws.state.update_conversation_meta(cid,locked=False,space="School")
        self.assertEqual(self.change(self.a,cid,True).status_code,400)
        self.assertFalse(next(c for c in ws.state.list_conversations() if c["id"]==cid)["studyMode"])
        self.assertEqual(self.send(self.a,"__draft__","project",studyMode=True,draftProject="School").status_code,409)

    def test_temp_is_ephemeral_and_uses_only_allowed_context(self):
        self.signup(self.a,"Temporary")
        self.a.get("/api/conversations")
        ws=next(iter(self.accounts.workspaces.values()))
        adapter=Capture();ws.adapter=adapter
        ws.state.change_memory({"action":"save","note":"My maths teacher is Synthetic."})
        before=ws.state.list_conversations()
        self.send(self.a,"__temp__","My maths teacher?",studyMode=True,
                  temporaryContext=[{"role":"user","content":"Fractions"}]).raise_for_status()
        self.assertEqual(adapter.last[1]["instructions"],STUDY_GUIDANCE)
        self.assertNotIn("memory",adapter.last[1])
        self.assertEqual(adapter.last[0][0]["content"],"Fractions")
        self.assertEqual(before,ws.state.list_conversations())
        self.assertFalse(ws.history(thread_id="__temp__"))
        self.send(self.a,"__temp__","New temporary session").raise_for_status()
        self.assertNotIn(STUDY_GUIDANCE,adapter.last[1]["instructions"])

    def test_tutoring_does_not_skip_model_for_arithmetic(self):
        capture=Capture()
        router=HybridRouterAdapter(capture,lambda: {})
        with patch.object(router,"_active",return_value=(capture,{})):
            router.reply([{"role":"user","content":"2+2"}],guided_study=True,instructions=STUDY_GUIDANCE)
            self.assertEqual(capture.last[1]["instructions"],STUDY_GUIDANCE)
            self.assertNotIn("guided_study",capture.last[1])
            capture.last=None
            router.reply([{"role":"user","content":"2+2"}])
            self.assertIsNone(capture.last)
