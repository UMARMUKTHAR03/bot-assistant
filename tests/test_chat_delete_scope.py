"""Opt-in trash is limited to owner-local, exclusively associated chat files."""
import unittest
from tests import test_locked_file_provenance

class ChatDeleteScopeTests(unittest.TestCase):
    setUp=test_locked_file_provenance.LockedFileProvenanceTests.setUp
    client=test_locked_file_provenance.LockedFileProvenanceTests.client
    signup=test_locked_file_provenance.LockedFileProvenanceTests.signup
    act=test_locked_file_provenance.LockedFileProvenanceTests.act
    space=test_locked_file_provenance.LockedFileProvenanceTests.space
    listed=test_locked_file_provenance.LockedFileProvenanceTests.listed
    upload=test_locked_file_provenance.LockedFileProvenanceTests.upload

    def send(self, attachments, thread="__draft__"):
        response=self.a.post("/api/chat",json={"threadId":thread,
            "message":"Hello fixture", "attachments":attachments})
        response.raise_for_status()
        return response.json()["threadId"]

    def test_default_preserves_files_and_explicit_scope_only_trashes_exclusive(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        keep=self.upload(self.a,"default.txt",b"default")
        tid=self.send([keep])
        self.act(self.a,"delete",id=tid).raise_for_status()
        self.assertIn(keep["blobId"],self.listed(self.a))
        exclusive=self.upload(self.a,"exclusive.txt",b"exclusive")
        reuse=self.upload(self.a,"reused.txt",b"reused")
        projectfile=self.upload(self.a,"project.txt",b"project")
        standalone=self.upload(self.a,"standalone.txt",b"standalone",chat=False)
        tid=self.send([exclusive,reuse,projectfile,standalone])
        other=self.send([reuse])
        pid=self.act(self.a,"project-create",name="Preserved").json()["projects"][0]["id"]
        self.space(self.a,"project-file-add",projectId=pid,id=projectfile["blobId"],source="uploaded").raise_for_status()
        self.assertEqual(self.act(self.b,"delete",id=tid,trashOriginFiles=True).status_code,400)
        self.assertEqual(self.act(self.a,"delete",id=tid,trashOriginFiles="true").status_code,400)
        self.act(self.a,"lock",id=tid,locked=True).raise_for_status()
        self.assertEqual(self.act(self.a,"delete",id=tid,trashOriginFiles=True).status_code,400)
        self.act(self.a,"lock",id=tid,locked=False).raise_for_status()
        self.act(self.a,"delete",id=tid,trashOriginFiles=True).raise_for_status()
        fid=exclusive["blobId"]
        self.assertEqual(self.a.get("/api/blobs/"+fid).status_code,404)
        self.assertEqual(self.b.get("/api/blobs/"+fid).status_code,404)
        self.assertNotIn(fid,self.listed(self.a))
        for item in (reuse,projectfile,standalone,keep):
            self.assertIn(item["blobId"],self.listed(self.a))
            self.assertEqual(self.a.get("/api/blobs/"+item["blobId"]).status_code,200)
        self.assertEqual(self.a.get("/api/history?thread="+other).status_code,200)
        trash=self.space(self.a,"trash-list").json()["files"]
        self.assertEqual({item["id"] for item in trash},{fid})
        self.space(self.a,"trash-restore",id=fid,source="uploaded",confirm=True).raise_for_status()
        self.assertEqual(self.a.get("/api/blobs/"+fid).content,b"exclusive")

    def test_generated_chat_origin_is_recoverable(self):
        self.signup(self.a,"Alice")
        result=self.a.post("/api/chat",json={"threadId":"__draft__",
            "message":"Create a text file containing fixture result"}).json()
        fid=result["messages"][-1]["files"][0]["id"]
        self.assertIn(fid,self.listed(self.a))
        self.act(self.a,"delete",id=result["threadId"],trashOriginFiles=True).raise_for_status()
        self.assertEqual(self.a.get("/api/files/"+fid).status_code,404)
        self.space(self.a,"trash-restore",source="generated",id=fid,confirm=True).raise_for_status()
        self.assertEqual(self.a.get("/api/files/"+fid).status_code,200)

if __name__=="__main__":
    unittest.main()
