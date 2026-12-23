"""Real signed-in project file linking/reuse, owner and sibling boundaries."""
import base64
import sqlite3
import unittest
from unittest.mock import patch

from app import Chat
from backend.model import MockAdapter
from backend import projects
from tests import test_accounts


class ProjectFileTests(unittest.TestCase):
    setUp = test_accounts.HostedTests.setUp
    client = test_accounts.HostedTests.client
    signup = test_accounts.HostedTests.signup

    def action(self,client,action,**data):
        return client.post("/api/conversations",json={"action":action,**data})

    def create(self,client,name):
        result=self.action(client,"project-create",name=name)
        self.assertEqual(result.status_code,200,result.text)
        return next(p["id"] for p in result.json()["projects"] if p["name"]==name)

    def space(self,client,action,**data):
        return client.post("/api/workspace",json={"action":action,**data})

    def test_explicit_link_reuse_and_delete_scope(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        a=self.create(self.a,"A")
        b=self.create(self.a,"B")
        other=self.create(self.b,"A")
        raw=b"PROJECT_FILE_FIXTURE_ALPHA"
        fid=self.space(self.a,"create",name="alpha.txt",text=raw.decode()).json()["id"]
        gen={"id":fid,"source":"generated"}
        blob=self.a.post("/api/attachments",content=b"UPLOADED_FIXTURE_BETA",headers={"X-File-Name":"beta.txt"}).json()
        upl={"id":blob["blobId"],"source":"uploaded"}
        self.assertEqual(self.space(self.a,"project-files",projectId=a).json()["files"],[])
        self.space(self.a,"project-file-add",projectId=a,**gen).raise_for_status()
        self.space(self.a,"project-file-add",projectId=a,**gen).raise_for_status()
        self.space(self.a,"project-file-add",projectId=b,**upl).raise_for_status()
        self.assertEqual([f["id"] for f in self.space(self.a,"project-files",projectId=a).json()["files"]],[fid])
        self.assertEqual([f["id"] for f in self.space(self.a,"project-files",projectId=b).json()["files"]],[upl["id"]])
        self.assertEqual(self.space(self.a,"project-file-download",projectId=b,**gen).status_code,400)
        self.assertEqual(self.space(self.a,"project-file-remove",projectId=b,**gen).status_code,400)
        self.assertEqual(self.space(self.b,"project-files",projectId=a).status_code,400)
        self.assertEqual(self.space(self.b,"project-file-add",projectId=other,**gen).status_code,400)
        self.assertEqual(self.space(self.b,"project-file-download",projectId=a,**gen).status_code,400)
        received=self.space(self.a,"project-file-download",projectId=a,**gen).json()
        self.assertEqual(base64.b64decode(received["data"]),raw)
        self.assertEqual(self.space(self.a,"project-files",projectId=b).json()["files"][0]["size"],len(b"UPLOADED_FIXTURE_BETA"))
        seen=[]
        def capture(adapter,messages,**opts):
            seen.append(messages[-1].get("attachments",[]))
            return "Fixture"
        with patch.object(MockAdapter,"reply",capture):
            def send(pid,name,attachments=None):
                r=self.a.post("/api/chat",json={"threadId":"__draft__","draftProject":name,
                    "draftProjectId":pid,"message":"Read this","attachments":attachments or []})
                self.assertEqual(r.status_code,200,r.text)
            send(a,"A")
            send(b,"B")
            send(None,"General")
            self.assertEqual(seen,[[],[],[]])
            attachment=self.a.post("/api/attachments",content=raw,headers={"X-File-Name":received["name"]}).json()
            send(a,"A",[attachment])
            self.assertIn(raw.decode(),seen[-1][0]["content"])
        self.action(self.a,"project-rename",id=a,name="Renamed").raise_for_status()
        self.assertEqual(self.space(self.a,"project-files",projectId=a).json()["files"][0]["id"],fid)
        self.space(self.a,"project-file-add",projectId=b,**gen).raise_for_status()
        self.space(self.a,"project-file-remove",projectId=a,**gen).raise_for_status()
        self.assertEqual(self.a.get("/api/files/"+fid).content,raw)
        self.assertEqual(len(self.space(self.a,"project-files",projectId=b).json()["files"]),2)
        self.action(self.a,"project-delete",id=a,confirm=True).raise_for_status()
        self.assertEqual(self.a.get("/api/files/"+fid).content,raw)
        self.assertEqual(self.space(self.a,"project-files",projectId=a).status_code,400)
        self.space(self.a,"delete",**gen).raise_for_status()
        self.assertEqual(self.space(self.a,"project-file-download",projectId=b,**gen).status_code,400)
        # Legacy direct library delete endpoint must clean association as well.
        self.a.post("/api/space/files",json={"action":"delete",**upl}).raise_for_status()
        self.assertEqual(self.space(self.a,"project-files",projectId=b).json()["files"],[])

    def test_migration_restart_and_project_delete_keeps_library(self):
        path=self.root/"fixture-project-files.sqlite3"
        chat=Chat(path,MockAdapter())
        state=chat.state
        result=projects.mutate(state,"project-create",{"name":"Legacy"})
        project=result["projects"][0]["id"]
        with sqlite3.connect(path) as db:
            db.execute("DROP TABLE chat_project_files")
        chat=Chat(path,MockAdapter())
        from backend.workspace_api import space
        item=space(chat,{"action":"create","name":"file.txt","text":"fixture"})["id"]
        space(chat,{"action":"project-file-add","projectId":project,"id":item,"source":"generated"})
        chat=Chat(path,MockAdapter())
        self.assertEqual(space(chat,{"action":"project-files","projectId":project})["files"][0]["id"],item)
        projects.mutate(chat.state,"project-delete",{"id":project,"confirm":True})
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM chat_project_files").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM generated_files").fetchone()[0],1)
