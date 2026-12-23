"""Project source direct upload and saved-reply snapshots via real account HTTP."""
import base64
import unittest
from unittest.mock import patch
from backend.model import MockAdapter
from backend import projects
from tests import test_accounts


class ProjectSourceActions(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def converse(self,client,action,**kw):
        return client.post("/api/conversations",json={"action":action,**kw})
    def source(self,client,action,**kw):
        return client.post("/api/workspace",json={"action":action,**kw})
    def project(self,client,name):
        result=self.converse(client,"project-create",name=name)
        return next(p["id"] for p in result.json()["projects"] if p["name"]==name)
    def test_direct_upload_preview_download_and_reply_snapshot(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        a,b=self.project(self.a,"A"),self.project(self.a,"B")
        c=self.project(self.b,"A")
        raw=b"private project upload"
        payload=dict(projectId=a,name="direct.txt",data=base64.b64encode(raw).decode())
        self.assertEqual(self.source(self.b,"project-file-upload",**payload).status_code,400)
        self.assertEqual(self.source(self.a,"project-file-upload",**{**payload,"name":"bad.exe"}).status_code,400)
        self.assertEqual(self.source(self.a,"project-files",projectId=a).json()["files"],[])
        uploaded=self.source(self.a,"project-file-upload",**payload)
        self.assertEqual(uploaded.status_code,200,uploaded.text)
        key=dict(id=uploaded.json()["id"],source="uploaded")
        self.assertEqual(uploaded.json()["source"],"uploaded")
        self.assertEqual(self.source(self.a,"project-file-preview",projectId=a,**key).json()["text"],raw.decode())
        self.assertEqual(base64.b64decode(self.source(self.a,"project-file-download",projectId=a,**key).json()["data"]),raw)
        self.assertEqual(self.source(self.a,"project-file-preview",projectId=b,**key).status_code,400)
        self.assertEqual(self.source(self.b,"project-file-preview",projectId=c,**key).status_code,400)
        self.assertEqual(self.source(self.a,"project-files",projectId=b).json()["files"],[])
        state=next(s.state for s in self.accounts.workspaces.values() if any(p["id"]==a for p in projects.list_projects(s.state)))
        state.change({"action":"instructions","instructions":"GLOBAL_FIXTURE"})
        self.converse(self.a,"project-instructions",id=a,instructions="PROJECT_FIXTURE").raise_for_status()
        recorded=[]
        def capture(adapter,messages,**options):
            recorded.append((messages[-1].get("attachments"),options.get("instructions","")))
            return "Private assistant snapshot"
        with patch.object(MockAdapter,"reply",capture):
            reply=self.a.post("/api/chat",json={"threadId":"__draft__","draftProject":"A","draftProjectId":a,"message":"Hello"}).json()
            general=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Hello"}).json()
        self.assertNotIn("GLOBAL_FIXTURE",recorded[0][1])
        self.assertIn("PROJECT_FIXTURE",recorded[0][1])
        self.assertIn("GLOBAL_FIXTURE",recorded[1][1])
        self.assertIsNone(recorded[0][0])
        thread=reply["threadId"]
        user,assistant=reply["messages"]
        data=dict(projectId=a,threadId=thread,replyId=assistant["id"],expectedText=assistant["content"])
        self.assertEqual(self.source(self.a,"project-file-save-response",**{**data,"projectId":b}).status_code,400)
        self.assertEqual(self.source(self.b,"project-file-save-response",**{**data,"projectId":c}).status_code,400)
        self.assertEqual(self.source(self.a,"project-file-save-response",**{**data,"replyId":user["id"]}).status_code,400)
        self.assertEqual(self.source(self.a,"project-file-save-response",**{**data,"expectedText":"stale"}).status_code,400)
        self.assertEqual(self.source(self.a,"project-file-save-response",**{**data,"threadId":"__temp__"}).status_code,400)
        self.converse(self.a,"lock",id=thread,locked=True).raise_for_status()
        self.assertEqual(self.source(self.a,"project-file-save-response",**data).status_code,400)
        self.converse(self.a,"lock",id=thread,locked=False).raise_for_status()
        saved=self.source(self.a,"project-file-save-response",**data)
        self.assertEqual(saved.status_code,200,saved.text)
        savedkey=dict(id=saved.json()["id"],source="generated")
        self.assertEqual(self.source(self.a,"project-file-preview",projectId=a,**savedkey).json()["text"],assistant["content"])
        self.converse(self.a,"delete",id=thread).raise_for_status()
        self.assertEqual(self.source(self.a,"project-file-preview",projectId=a,**savedkey).json()["text"],assistant["content"])
        self.assertEqual(self.source(self.a,"project-files",projectId=b).json()["files"],[])
