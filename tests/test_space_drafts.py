"""Private source-backed same-ID draft edits, optimistic revision and history."""
import base64
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch
from app import Chat
from backend import projects,space_drafts,storage
from backend.model import MockAdapter
from tests import test_accounts


class SpaceDraftTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def space(self,client,action,**data):
        return client.post("/api/workspace",json={"action":action,**data})
    def create(self,client,name="draft.md",text="First draft"):
        r=self.space(client,"create",name=name,text=text)
        self.assertEqual(r.status_code,200,r.text)
        return {"id":r.json()["id"],"source":"generated"}

    def test_owner_and_same_id_optimistic_edit_restore_and_trash(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        key=self.create(self.a)
        other=self.create(self.b)
        first=self.space(self.a,"draft-open",**key).json()
        self.assertEqual(first["text"],"First draft")
        self.assertEqual(first["versions"],[])
        self.assertEqual(self.space(self.b,"draft-open",**key).status_code,400)
        self.assertEqual(self.space(self.a,"draft-open",**other).status_code,400)
        project=self.a.post("/api/conversations",json={"action":"project-create","name":"Fixture"}).json()["projects"][0]["id"]
        self.space(self.a,"project-file-add",projectId=project,**key).raise_for_status()
        changed=self.space(self.a,"draft-save",**key,text="Second draft",expectedToken=first["token"])
        self.assertEqual(changed.status_code,200,changed.text)
        second=changed.json()
        self.assertEqual(self.a.get("/api/files/"+key["id"]).content,b"Second draft")
        self.assertEqual(len(second["versions"]),1)
        version=second["versions"][0]["version"]
        self.assertEqual(self.space(self.a,"draft-save",**key,text="Stale",expectedToken=first["token"]).status_code,400)
        self.assertEqual(self.space(self.b,"draft-version",**key,version=version).status_code,400)
        self.assertEqual(self.space(self.a,"draft-version",**key,version=version).json()["text"],"First draft")
        self.assertEqual(self.space(self.a,"draft-restore",**key,version=version,expectedToken=second["token"]).status_code,400)
        restored=self.space(self.a,"draft-restore",**key,version=version,expectedToken=second["token"],confirm=True)
        self.assertEqual(restored.status_code,200,restored.text)
        self.assertEqual(self.a.get("/api/files/"+key["id"]).content,b"First draft")
        self.assertEqual(len(restored.json()["versions"]),2)
        self.assertEqual(self.space(self.a,"project-files",projectId=project).json()["files"][0]["id"],key["id"])
        self.space(self.a,"delete",**key).raise_for_status()
        self.assertEqual(self.space(self.a,"draft-open",**key).status_code,400)
        self.assertEqual(self.space(self.a,"draft-version",**key,version=version).status_code,400)
        self.assertEqual(self.space(self.a,"draft-restore",**key,version=version,expectedToken=second["token"],confirm=True).status_code,400)
        self.space(self.a,"trash-restore",**key,confirm=True).raise_for_status()
        self.assertEqual(len(self.space(self.a,"draft-open",**key).json()["versions"]),2)
        self.assertEqual(self.space(self.a,"project-files",projectId=project).json()["files"],[])
        self.space(self.a,"delete",**key).raise_for_status()
        self.space(self.a,"trash-delete",**key,confirm=True).raise_for_status()
        self.assertEqual(self.space(self.a,"draft-version",**key,version=version).status_code,400)
        state=next(s.state for s in self.accounts.workspaces.values()
                   if any(p["id"]==project for p in projects.list_projects(s.state)))
        with sqlite3.connect(state.database) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM space_draft_versions WHERE file_id=?",(key["id"],)).fetchone()[0],0)

    def test_bounded_versions_unsupported_upload_and_locked_origin(self):
        self.signup(self.a,"Alice")
        key=self.create(self.a,name="bounded.txt")
        current=self.space(self.a,"draft-open",**key).json()
        with patch.object(space_drafts,"MAX_HISTORY_BYTES",1):
            self.assertEqual(self.space(self.a,"draft-save",**key,text="Failed",expectedToken=current["token"]).status_code,400)
        self.assertEqual(self.a.get("/api/files/"+key["id"]).content,b"First draft")
        for i in range(12):
            r=self.space(self.a,"draft-save",**key,text=f"Revision {i}",expectedToken=current["token"])
            self.assertEqual(r.status_code,200,r.text)
            current=r.json()
        self.assertEqual(len(current["versions"]),10)
        self.assertEqual(self.space(self.a,"draft-version",**key,version=1).status_code,400)
        upload=self.space(self.a,"upload",name="upload.txt",data=base64.b64encode(b"Uploaded file").decode()).json()["id"]
        self.assertEqual(self.space(self.a,"draft-open",id=upload,source="generated").status_code,400)
        state=next(iter(self.accounts.workspaces.values())).state
        cid=state.create_conversation()["id"]
        # Synthetic known-origin marker: verify all draft routes enforce lock
        # even on a source-backed original. Normal Space originals are standalone.
        with sqlite3.connect(state.database) as db:
            db.execute("UPDATE chat_file_origins SET thread_id=? WHERE source='generated' AND file_id=?",(cid,key["id"]))
        state.update_conversation_meta(cid,locked=True)
        version=current["versions"][0]["version"]
        self.assertEqual(self.space(self.a,"draft-open",**key).status_code,400)
        self.assertEqual(self.space(self.a,"draft-version",**key,version=version).status_code,400)
        self.assertEqual(self.space(self.a,"draft-save",**key,text="Hidden",expectedToken=current["token"]).status_code,400)
        self.assertEqual(self.space(self.a,"draft-restore",**key,version=version,expectedToken=current["token"],confirm=True).status_code,400)
        state.update_conversation_meta(cid,locked=False)
        self.assertEqual(self.space(self.a,"draft-open",**key).json()["text"],"Revision 11")

    def test_local_libsql_driver_edit_and_restore(self):
        try:import libsql
        except ImportError:self.skipTest("Pinned libSQL driver unavailable.")
        path=self.root/"draft-libsql.db"
        def connect(p):
            db=storage.Connection(libsql.connect(database=str(p)))
            db.execute("PRAGMA foreign_keys=ON")
            return db
        from backend.workspace_api import space
        with patch.object(storage,"connect",connect):
            chat=Chat(path,MockAdapter())
            with patch.object(storage,"remote_enabled",return_value=True):
                key={"id":space(chat,{"action":"create","name":"native.md","text":"Native original"})["id"],"source":"generated"}
                current=space(chat,{"action":"draft-open",**key})
                note=space(chat,{"action":"draft-note-create",**key,"expectedToken":current["token"],
                                 "start":0,"end":6,"excerpt":"Native","note":"Driver note"})
                self.assertTrue(note["notes"][0]["anchored"])
                edited=space(chat,{"action":"draft-save",**key,"text":"Native revision","expectedToken":current["token"]})
                self.assertFalse(space(chat,{"action":"draft-notes",**key})["notes"][0]["anchored"])
                self.assertEqual(chat.get_generated_file(key["id"])[2],b"Native revision")
                with closing(connect(path)) as db:
                    self.assertGreater(storage.retained_file_bytes(db,"generated"),len(b"Native revision"))
                space(chat,{"action":"draft-restore",**key,"version":edited["versions"][0]["version"],"expectedToken":edited["token"],"confirm":True})
                self.assertEqual(chat.get_generated_file(key["id"])[2],b"Native original")
                self.assertTrue(space(chat,{"action":"draft-notes",**key})["notes"][0]["anchored"])
                space(chat,{"action":"delete",**key})
                space(chat,{"action":"trash-delete",**key,"confirm":True})
                with closing(connect(path)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM space_draft_versions").fetchone()[0],0)
                    self.assertEqual(db.execute("SELECT count(*) FROM space_draft_notes").fetchone()[0],0)


    def test_private_notes_exact_unicode_revision_and_owner_lifecycle(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        text="Plan 😀 café. Plan repeat."
        quote="😀 café"
        key=self.create(self.a,name="notes.md",text=text)
        current=self.space(self.a,"draft-open",**key).json()
        start=text.index(quote);end=start+len(quote)
        data=dict(expectedToken=current["token"],start=start,end=end,excerpt=quote,note="Check this passage")
        self.assertEqual(self.space(self.b,"draft-note-create",**key,**data).status_code,400)
        self.assertEqual(self.space(self.a,"draft-note-create",**key,**{**data,"start":0}).status_code,400)
        self.assertEqual(self.space(self.a,"draft-notes",**key).json()["notes"],[])
        created=self.space(self.a,"draft-note-create",**key,**data)
        self.assertEqual(created.status_code,200,created.text)
        item=created.json()["notes"][0]
        self.assertTrue(item["anchored"])
        self.assertEqual(item["excerpt"],quote)
        self.assertEqual(item["start"],start)
        with patch.object(space_drafts,"MAX_NOTES_PER_FILE",1):
            self.assertEqual(self.space(self.a,"draft-note-create",**key,**data).status_code,400)
        self.assertEqual(self.space(self.b,"draft-notes",**key).status_code,400)
        self.assertEqual(self.space(self.b,"draft-note-delete",**key,noteId=item["id"],confirm=True).status_code,400)
        moved=self.space(self.a,"draft-save",**key,text="Moved "+text,expectedToken=current["token"]).json()
        detached=self.space(self.a,"draft-notes",**key).json()["notes"][0]
        self.assertFalse(detached["anchored"])
        self.assertEqual(detached["excerpt"],quote)
        self.assertEqual(self.space(self.a,"draft-note-create",**key,**data).status_code,400)
        self.space(self.a,"draft-restore",**key,version=moved["versions"][0]["version"],expectedToken=moved["token"],confirm=True).raise_for_status()
        self.assertTrue(self.space(self.a,"draft-notes",**key).json()["notes"][0]["anchored"])
        for workspace in self.accounts.workspaces.values():
            with closing(sqlite3.connect(workspace.state.database)) as db:
                if db.execute("SELECT 1 FROM generated_files WHERE id=?",(key["id"],)).fetchone():
                    state=workspace.state
                    break
        else: self.fail("Fixture owner not found")
        cid=state.create_conversation()["id"]
        with sqlite3.connect(state.database) as db:
            db.execute("UPDATE chat_file_origins SET thread_id=? WHERE source='generated' AND file_id=?",(cid,key["id"]))
        state.update_conversation_meta(cid,locked=True)
        self.assertEqual(self.space(self.a,"draft-notes",**key).status_code,400)
        self.assertEqual(self.space(self.a,"draft-note-delete",**key,noteId=item["id"],confirm=True).status_code,400)
        state.update_conversation_meta(cid,locked=False)
        self.assertEqual(self.space(self.a,"draft-note-delete",**key,noteId=item["id"]).status_code,400)
        self.space(self.a,"draft-note-delete",**key,noteId=item["id"],confirm=True).raise_for_status()
        self.assertEqual(self.space(self.a,"draft-notes",**key).json()["notes"],[])
        self.space(self.a,"draft-note-create",**key,**data).raise_for_status()
        self.space(self.a,"delete",**key).raise_for_status()
        self.assertEqual(self.space(self.a,"draft-notes",**key).status_code,400)
        self.space(self.a,"trash-delete",**key,confirm=True).raise_for_status()
        with sqlite3.connect(state.database) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM space_draft_notes WHERE file_id=?",(key["id"],)).fetchone()[0],0)
