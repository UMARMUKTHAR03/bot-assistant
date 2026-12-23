"""Real signed-in recoverable Space trash, exact bytes and owner/privacy boundary."""
import sqlite3
from contextlib import closing
import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from tests import test_accounts
from backend import file_trash, storage
from app import Chat
from backend.model import MockAdapter


class FileTrashTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def space(self,client,action,**fields):
        return client.post("/api/workspace",json={"action":action,**fields})
    def converse(self,client,action,**fields):
        return client.post("/api/conversations",json={"action":action,**fields})
    def create(self,client,name,content):
        r=self.space(client,"create",name=name,text=content)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()["id"]
    def trashed(self,client):
        return {f["id"]:f for f in self.space(client,"trash-list").json()["files"]}

    def test_trash_restore_permanent_delete_owner_and_no_project_links(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        fid=self.create(self.a,"restore fixture.txt","Original private bytes")
        key={"source":"generated","id":fid}
        project=self.converse(self.a,"project-create",name="Project").json()["projects"][0]["id"]
        self.space(self.a,"project-file-add",projectId=project,**key).raise_for_status()
        self.space(self.a,"preview",**key).raise_for_status()
        self.assertEqual(self.space(self.b,"delete",**key).status_code,400)
        self.space(self.a,"delete",**key).raise_for_status()
        self.assertEqual(self.a.get("/api/files/"+fid).status_code,404)
        self.assertNotIn(fid,{f["id"] for f in self.space(self.a,"list").json()["files"]})
        self.assertEqual(self.converse(self.a,"global-search",query="restore fixture",category="files").json()["files"],[])
        self.assertEqual(self.converse(self.a,"search-result",kind="file",**key).status_code,400)
        self.assertEqual(self.space(self.a,"project-files",projectId=project).json()["files"],[])
        self.assertEqual(self.space(self.a,"project-file-add",projectId=project,**key).status_code,400)
        for action in ("preview","download","rename","delete"):
            self.assertEqual(self.space(self.a,action,**key,name="new.txt").status_code,400)
        self.assertEqual(self.trashed(self.b),{})
        self.assertEqual(self.space(self.b,"trash-restore",**key,confirm=True).status_code,400)
        item=self.trashed(self.a)[fid]
        self.assertEqual(item["name"],"restore fixture.txt")
        self.assertNotIn("data",item)
        self.assertEqual(self.space(self.a,"trash-restore",**key).status_code,400)
        self.space(self.a,"trash-restore",**key,confirm=True).raise_for_status()
        self.assertEqual(self.a.get("/api/files/"+fid).content,b"Original private bytes")
        restored=next(f for f in self.space(self.a,"list").json()["files"] if f["id"]==fid)
        self.assertIsNone(restored["openedAt"])
        self.assertEqual(self.space(self.a,"project-files",projectId=project).json()["files"],[])
        self.a.post("/api/space/files",json={"action":"delete",**key}).raise_for_status()
        self.assertIn(fid,self.trashed(self.a))
        self.assertEqual(self.space(self.a,"trash-delete",**key).status_code,400)
        self.assertEqual(self.space(self.b,"trash-delete",**key,confirm=True).status_code,400)
        self.space(self.a,"trash-delete",**key,confirm=True).raise_for_status()
        self.assertEqual(self.space(self.a,"trash-restore",**key,confirm=True).status_code,400)
        self.assertEqual(self.trashed(self.a),{})
        live=self.create(self.a,"retain.txt","Still active")
        other=self.create(self.a,"trash.txt","Delete permanently")
        self.space(self.a,"delete",id=other,source="generated").raise_for_status()
        self.assertEqual(self.space(self.a,"trash-empty").status_code,400)
        self.space(self.a,"trash-empty",confirm=True).raise_for_status()
        self.assertEqual(self.a.get("/api/files/"+live).content,b"Still active")
        self.assertEqual(self.space(self.a,"trash-restore",id=other,source="generated",confirm=True).status_code,400)

    def test_uploaded_attachment_guard_expiry_and_retained_quota(self):
        self.signup(self.a,"Alice")
        upload=self.a.post("/api/attachments",headers={"X-File-Name":"fixture.txt","X-Chat-Upload":"1"},content=b"Private fixture").json()
        fid=upload["blobId"];key={"source":"uploaded","id":fid}
        state=next(iter(self.accounts.workspaces.values())).state
        with sqlite3.connect(state.database) as db:
            before=storage.retained_file_bytes(db,"uploaded")
        self.space(self.a,"delete",**key).raise_for_status()
        with sqlite3.connect(state.database) as db:
            self.assertEqual(storage.retained_file_bytes(db,"uploaded"),before)
        r=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Read file","attachments":[upload]})
        self.assertEqual(r.status_code,409,r.text)
        self.assertEqual(self.a.get("/api/blobs/"+fid).status_code,404)
        self.space(self.a,"trash-restore",**key,confirm=True).raise_for_status()
        self.assertEqual(self.a.get("/api/blobs/"+fid).content,b"Private fixture")
        self.space(self.a,"delete",**key).raise_for_status()
        with sqlite3.connect(state.database) as db:
            db.execute("UPDATE space_trash SET expires_at=? WHERE id=?",((datetime.now(timezone.utc)-timedelta(days=1)).isoformat(),fid))
        self.assertEqual(self.trashed(self.a),{})
        self.assertEqual(self.space(self.a,"trash-restore",**key,confirm=True).status_code,400)
        with sqlite3.connect(state.database) as db:
            self.assertEqual(storage.retained_file_bytes(db,"uploaded"),0)
        self.assertEqual(self.a.post("/api/chat",json={"threadId":"__draft__","message":"Read again","attachments":[upload]}).status_code,409)

    def test_atomic_move_rollback_and_bound_never_discard_live_file(self):
        self.signup(self.a,"Alice")
        first=self.create(self.a,"first.txt","First")
        second=self.create(self.a,"second.txt","Second")
        state=next(iter(self.accounts.workspaces.values())).state
        with patch.object(file_trash,"MAX_FILES",1):
            self.space(self.a,"delete",id=first,source="generated").raise_for_status()
            self.assertEqual(self.space(self.a,"delete",id=second,source="generated").status_code,400)
        self.assertEqual(self.a.get("/api/files/"+second).content,b"Second")
        with sqlite3.connect(state.database) as db:
            db.execute("""CREATE TRIGGER fixture_fail BEFORE DELETE ON generated_files BEGIN
                          SELECT RAISE(ABORT,'fixture rollback'); END""")
        self.assertGreaterEqual(self.space(self.a,"delete",id=second,source="generated").status_code,400)
        self.assertEqual(self.a.get("/api/files/"+second).content,b"Second")
        self.assertNotIn(second,self.trashed(self.a))
        path=self.root/"restart-trash.sqlite3"
        chat=Chat(path,MockAdapter())
        from backend.workspace_api import space
        fid=space(chat,{"action":"create","name":"restart.txt","text":"Persistent bytes"})["id"]
        space(chat,{"action":"delete","id":fid,"source":"generated"})
        reopened=Chat(path,MockAdapter())
        self.assertEqual(space(reopened,{"action":"trash-list"})["files"][0]["id"],fid)
        self.assertIsNone(reopened.get_generated_file(fid))


    def test_locked_origin_hidden_in_trash_cannot_restore_or_permanently_delete(self):
        self.signup(self.a,"Alice")
        upload=self.a.post("/api/attachments",headers={"X-File-Name":"private locked filename.txt","X-Chat-Upload":"1"},content=b"Private locked bytes").json()
        fid=upload["blobId"];key={"source":"uploaded","id":fid}
        thread=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Hello","attachments":[upload]}).json()["threadId"]
        self.space(self.a,"delete",**key).raise_for_status()
        visible=self.create(self.a,"visible.txt","Visible independent file")
        self.space(self.a,"delete",id=visible,source="generated").raise_for_status()
        self.converse(self.a,"lock",id=thread,locked=True).raise_for_status()
        listing=self.space(self.a,"trash-list").json()
        self.assertEqual([f["id"] for f in listing["files"]],[visible])
        self.assertEqual(listing["lockedCount"],1)
        self.assertNotIn("private locked filename",str(listing))
        self.assertEqual(self.space(self.a,"trash-restore",**key,confirm=True).status_code,400)
        self.assertEqual(self.space(self.a,"trash-delete",**key,confirm=True).status_code,400)
        self.space(self.a,"trash-empty",confirm=True).raise_for_status()
        self.assertEqual(self.space(self.a,"trash-list").json()["files"],[])
        self.assertEqual(self.space(self.a,"trash-list").json()["lockedCount"],1)
        self.converse(self.a,"lock",id=thread,locked=False).raise_for_status()
        self.assertEqual(self.space(self.a,"trash-list").json()["files"][0]["id"],fid)
        self.space(self.a,"trash-restore",**key,confirm=True).raise_for_status()
        self.assertEqual(self.a.get("/api/blobs/"+fid).content,b"Private locked bytes")

    def test_optional_local_libsql_driver_roundtrip(self):
        try:
            import libsql
        except ImportError:
            self.skipTest("Pinned local libsql driver not installed.")
        path=self.root/"libsql-trash.db"
        from backend.workspace_api import space
        def connect(p):
            conn=storage.Connection(libsql.connect(database=str(p)))
            conn.execute("PRAGMA foreign_keys=ON")
            return conn
        with patch.object(storage,"connect",connect):
            chat=Chat(path,MockAdapter())
            # Exercise the production-format wrapper and quota code with the
            # installed direct libSQL driver against a local file only.
            with patch.object(storage,"remote_enabled",return_value=True):
                fid=space(chat,{"action":"create","name":"native.txt","text":"Native driver fixture"})["id"]
                key={"source":"generated","id":fid}
                space(chat,{"action":"delete",**key})
                self.assertIsNone(chat.get_generated_file(fid))
                self.assertEqual(space(chat,{"action":"trash-list"})["files"][0]["id"],fid)
                with closing(connect(path)) as db:
                    self.assertEqual(storage.retained_file_bytes(db,"generated"),len(b"Native driver fixture"))
                space(chat,{"action":"trash-restore","confirm":True,**key})
                self.assertEqual(chat.get_generated_file(fid)[2],b"Native driver fixture")
                space(chat,{"action":"delete",**key})
                space(chat,{"action":"trash-delete","confirm":True,**key})
                self.assertEqual(space(chat,{"action":"trash-list"})["files"],[])
