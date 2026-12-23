"""Synthetic owner-scoped page navigation, independent storage and lifecycle."""
import base64
import sqlite3
import unittest
from unittest.mock import patch
from backend import space_pages
from tests import test_accounts

class PrivatePageTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def req(self,action,id=None,client=None,**kw):
        return (client or self.a).post("/api/workspace",json={"action":action,"source":"generated","id":id,**kw})
    def ok(self,action,id=None,**kw):
        r=self.req(action,id,**kw);self.assertEqual(r.status_code,200,r.text);return r.json()
    def create(self,name):
        return self.ok("create",name=name,text="Owner content")["id"]
    def child(self,parent,name):
        return self.ok("page-create-child",parent,name=name,text="New note")["id"]

    def test_navigation_same_id_across_rename_and_edit(self):
        self.signup(self.a,"Owner")
        self.ok("folder",folder="Private")
        root=self.ok("create",name="root.md",text="Original",folder="Private")["id"]
        child=self.child(root,"child.txt");grand=self.child(child,"deep.md")
        self.assertEqual(self.ok("page-navigation",grand)["ancestors"],
                         [{"id":root,"name":"root.md","folder":"Private"},{"id":child,"name":"child.txt","folder":"Private"}])
        self.ok("rename",root,name="new name.md")
        token=self.ok("draft-open",child)["token"]
        self.ok("draft-save",child,expectedToken=token,text="Saved")
        self.assertEqual(self.ok("page-navigation",child)["ancestors"][0]["name"],"new name.md")
        self.assertEqual(self.ok("page-navigation",root)["children"][0]["id"],child)
        self.assertEqual(self.ok("preview",child)["text"],"Saved")

    def test_trash_detaches_not_cascades_restore_does_not_relink(self):
        self.signup(self.a,"Owner")
        root=self.create("r.md");child=self.child(root,"c.md");grand=self.child(child,"g.md")
        self.ok("delete",child)
        self.assertEqual(self.req("page-navigation",child).status_code,400)
        self.assertEqual(self.req("page-create-child",child,name="stale.md",text="x").status_code,400)
        self.assertEqual(self.ok("page-navigation",root)["children"],[])
        self.assertEqual(self.ok("page-navigation",grand)["ancestors"],[])
        self.ok("trash-restore",child,confirm=True)
        nav=self.ok("page-navigation",child)
        self.assertEqual((nav["ancestors"],nav["children"]),([],[]))
        self.ok("delete",root);self.ok("trash-delete",root,confirm=True)
        self.assertEqual(self.ok("preview",grand)["text"],"New note")

    def test_ownership_provenance_and_unsupported_inputs(self):
        self.signup(self.a,"Owner")
        root=self.create("lonely.md");child=self.child(root,"child.md")
        self.assertEqual(self.req("page-navigation",root,client=self.b).status_code,401)
        self.signup(self.b,"Other")
        for action in ("page-navigation","page-create-child"):
            self.assertEqual(self.req(action,root,client=self.b,name="foreign.md",text="x").status_code,400)
        self.assertEqual(self.ok("list",client=self.b)["files"],[])
        upload=self.ok("upload",name="a.md",data=base64.b64encode(b"Upload").decode())["id"]
        unsupported=self.create("a.csv")
        for fid in (upload,unsupported):
            self.assertFalse(self.ok("preview",fid)["privatePage"])
            self.assertEqual(self.req("page-navigation",fid).status_code,400)
        for filename in ("a.html","a.pdf","../../cross.txt"):
            self.assertEqual(self.req("page-create-child",root,name=filename,text="No").status_code,400)
        state=next(s.state for s in self.accounts.workspaces.values() if self._contains(s.state.database,root))
        origin=state.create_conversation()["id"]
        with sqlite3.connect(state.database) as db:
            db.execute("UPDATE chat_file_origins SET thread_id=? WHERE file_id=? AND source='generated'",(origin,root))
        state.update_conversation_meta(origin,locked=True)
        self.assertEqual(self.ok("page-navigation",child)["ancestors"],[])
        self.assertEqual(self.req("page-navigation",root).status_code,400)
        self.assertEqual(self.req("page-create-child",root,name="stale.md",text="no").status_code,400)

    @staticmethod
    def _contains(path,fid):
        from contextlib import closing
        with closing(sqlite3.connect(path)) as db:
            return db.execute("SELECT 1 FROM generated_files WHERE id=?",(fid,)).fetchone()

    def test_limits_do_not_leave_partial_files_or_reparent_existing(self):
        self.signup(self.a,"Owner")
        root=self.create("r.md");current=root
        for i in range(space_pages.MAX_DEPTH):current=self.child(current,f"{i}.md")
        before=len(self.ok("list")["files"])
        self.assertFalse(self.ok("page-navigation",current)["canCreate"])
        self.assertEqual(self.req("page-create-child",current,name="too-deep.md",text="No").status_code,400)
        with patch.object(space_pages,"MAX_CHILDREN",1):
            self.assertEqual(self.req("page-create-child",root,name="too-wide.md",text="No").status_code,400)
        with patch.object(space_pages,"MAX_LINKS",1):
            self.assertEqual(self.req("page-create-child",root,name="too-many.md",text="No").status_code,400)
        self.assertEqual(len(self.ok("list")["files"]),before)
        self.assertEqual(self.req("page-reparent",root,parentId=current).status_code,400)
        self.assertEqual(self.ok("page-navigation",root)["ancestors"],[])

    def test_local_libsql_navigation_and_detach(self):
        try:import libsql
        except ImportError:self.skipTest("Offline libSQL driver unavailable.")
        from backend import storage
        from backend.model import MockAdapter
        from backend.workspace_api import space
        from app import Chat
        def local(path):
            db=storage.Connection(libsql.connect(database=str(path)))
            db.execute("PRAGMA foreign_keys=ON")
            return db
        with patch.object(storage,"connect",local):
            chat=Chat(self.root/"pages-libsql.db",MockAdapter())
            with patch.object(storage,"remote_enabled",return_value=True):
                def action(op,fid="",**kw):
                    return space(chat,{"action":op,"source":"generated","id":fid,**kw})
                root=action("create",name="Local.md",text="First")["id"]
                child=action("page-create-child",root,name="Child.txt",text="Child")["id"]
                self.assertEqual(action("page-navigation",child)["ancestors"][0]["id"],root)
                action("delete",root)
                action("trash-restore",root,confirm=True)
                self.assertEqual(action("page-navigation",child)["ancestors"],[])
                self.assertEqual(action("preview",child)["text"],"Child")
