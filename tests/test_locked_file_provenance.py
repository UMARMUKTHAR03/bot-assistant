"""Known-origin locked-file hiding through signed-in local API, no legacy inference."""
import sqlite3
import base64
import unittest
from app import Chat
from backend.model import MockAdapter
from tests import test_accounts


class LockedFileProvenanceTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def act(self,client,action,**kw):
        return client.post("/api/conversations",json={"action":action,**kw})
    def space(self,client,action,**kw):
        return client.post("/api/workspace",json={"action":action,**kw})
    def listed(self,client):
        return {f["id"] for f in self.space(client,"list").json()["files"]}
    def upload(self,client,filename,raw,chat=True,temporary=False):
        headers={"X-File-Name":filename}
        if chat: headers["X-Chat-Upload"]="1"
        if temporary: headers["X-Temporary"]="1"
        r=client.post("/api/attachments",headers=headers,content=raw)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def test_real_upload_and_generated_origin_hidden_until_unlock(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        project=self.act(self.a,"project-create",name="Independent").json()["projects"][0]["id"]
        standalone=self.space(self.a,"create",name="standalone.txt",text="Independent source").json()["id"]
        legacy=self.upload(self.a,"legacy.txt",b"Ambiguous fixture",chat=False)
        origin=self.upload(self.a,"origin.txt",b"Chat origin fixture")
        pending=self.upload(self.a,"pending.txt",b"Not yet sent")
        temp=self.upload(self.a,"temp.txt",b"Temporary fixture",temporary=True)
        self.assertNotIn("blobId",temp)
        reply=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Create a text file containing fixture result",
                     "attachments":[origin,legacy]}).json()
        thread=reply["threadId"]
        generated=reply["messages"][-1]["files"][0]["id"]
        oid=origin["blobId"]
        self.assertEqual(self.listed(self.a),{standalone,legacy["blobId"],oid,pending["blobId"],generated})
        kinds={f["id"]:f["fileKind"] for f in self.space(self.a,"list").json()["files"]}
        self.assertEqual(kinds,{standalone:"created",legacy["blobId"]:"uploaded",oid:"uploaded",pending["blobId"]:"uploaded",generated:"created"})
        self.assertEqual(self.listed(self.b),set())
        self.assertEqual(self.b.get("/api/blobs/"+oid).status_code,404)
        self.space(self.a,"project-file-add",projectId=project,id=generated,source="generated").raise_for_status()
        self.act(self.a,"lock",id=thread,locked=True).raise_for_status()
        self.assertEqual(self.listed(self.a),{standalone,legacy["blobId"],pending["blobId"],generated})
        self.assertEqual({f["id"] for f in self.a.get("/api/space/files").json()["files"]},self.listed(self.a))
        self.assertEqual(self.a.get("/api/blobs/"+oid).status_code,404)
        for action in ("preview","download","delete","rename","move"):
            self.assertEqual(self.space(self.a,action,id=oid,source="uploaded",name="other.txt").status_code,400)
        self.assertEqual(self.a.post("/api/space/files",json={"action":"delete","id":oid,"source":"uploaded"}).status_code,400)
        self.assertEqual(self.space(self.a,"project-file-add",projectId=project,id=oid,source="uploaded").status_code,400)
        forged=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Read this","attachments":[origin]})
        self.assertEqual(forged.status_code,409,forged.text)
        # An independently linked file remains readable; removing the last link
        # does not delete the underlying blob and re-applies the origin rule.
        self.assertEqual(self.a.get("/api/files/"+generated).status_code,200)
        self.assertEqual(self.space(self.a,"project-file-download",projectId=project,id=generated,source="generated").status_code,200)
        self.space(self.a,"project-file-remove",projectId=project,id=generated,source="generated").raise_for_status()
        self.assertNotIn(generated,self.listed(self.a))
        self.assertEqual(self.a.get("/api/files/"+generated).status_code,404)
        self.assertEqual(self.space(self.a,"download",id=generated,source="generated").status_code,400)
        # Existing legacy/standalone files remain accessible, even if a legacy
        # attachment was referenced in the locked transcript.
        self.assertEqual(self.a.get("/api/blobs/"+legacy["blobId"]).content,b"Ambiguous fixture")
        self.assertEqual(self.a.get("/api/files/"+standalone).content,b"Independent source")
        self.act(self.a,"lock",id=thread,locked=False).raise_for_status()
        self.assertEqual(self.a.get("/api/blobs/"+oid).content,b"Chat origin fixture")
        self.assertEqual(self.a.get("/api/files/"+generated).status_code,200)
        self.assertIn(oid,self.listed(self.a))
        self.assertIn(generated,self.listed(self.a))
        self.assertEqual(self.listed(self.b),set())

    def test_migration_does_not_infer_or_delete_old_rows_and_restart_preserves_marker(self):
        path=self.root/"old.sqlite3"
        chat=Chat(path,MockAdapter())
        legacy=chat.save_blob("old.txt",b"Old fixture")
        origin=chat.save_blob("new.txt",b"New fixture",from_chat=True)
        created=chat.state.create_conversation()
        cid=created["id"]
        chat.turn("Hello",attachments=[{"name":"new.txt","content":"New fixture","blobId":origin}],thread_id=cid)
        chat.state.update_conversation_meta(cid,locked=True)
        restarted=Chat(path,MockAdapter())
        self.assertIsNone(restarted.get_generated_file(origin,uploaded=True))
        self.assertEqual(restarted.get_generated_file(legacy,uploaded=True)[2],b"Old fixture")
        with sqlite3.connect(path) as db:
            db.execute("DROP TABLE chat_file_origins")
        migrated=Chat(path,MockAdapter())
        self.assertEqual(migrated.get_generated_file(origin,uploaded=True)[2],b"New fixture")
        self.assertEqual(migrated.get_generated_file(legacy,uploaded=True)[2],b"Old fixture")
        self.assertTrue(all(f["fileKind"]=="unknown" for f in migrated.list_space_files()))


    def test_new_space_and_project_upload_kind_not_storage_table_name(self):
        self.signup(self.a,"Alice")
        pid=self.act(self.a,"project-create",name="Fixture").json()["projects"][0]["id"]
        encoded=base64.b64encode(b"upload fixture").decode()
        upload=self.space(self.a,"upload",name="upload.txt",data=encoded).json()["id"]
        project=self.space(self.a,"project-file-upload",projectId=pid,name="project.txt",data=encoded).json()["id"]
        create=self.space(self.a,"create",name="create.txt",text="created fixture").json()["id"]
        rows={f["id"]:f for f in self.space(self.a,"list").json()["files"]}
        # Preserve historical storage source and URLs, separate truthful kind.
        self.assertEqual((rows[upload]["source"],rows[upload]["fileKind"]),("generated","uploaded"))
        self.assertEqual((rows[project]["source"],rows[project]["fileKind"]),("uploaded","uploaded"))
        self.assertEqual(rows[create]["fileKind"],"created")
        self.assertEqual(self.space(self.a,"project-files",projectId=pid).json()["files"][0]["fileKind"],"uploaded")
        self.assertEqual({f["id"]:f["fileKind"] for f in self.a.get("/api/space/files").json()["files"]},
                         {upload:"uploaded",project:"uploaded",create:"created"})
