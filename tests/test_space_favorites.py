"""Saved Space favorites are owner-local, visible-file validated and privacy safe."""
import unittest
from contextlib import closing
from tests import test_accounts
from backend import storage,file_trash
from datetime import datetime,timedelta,timezone

class SpaceFavoriteTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def action(self,client,action,**fields):
        return client.post("/api/workspace",json={"action":action,**fields})
    def files(self,client):
        return {f["id"]:f for f in self.action(client,"list").json()["files"]}
    def test_favorite_owner_validation_lock_trash_and_restore(self):
        self.signup(self.a,"Alice"); self.signup(self.b,"Bob")
        file=self.action(self.a,"create",name="private.txt",text="private").json()["id"]
        key={"id":file,"source":"generated"}
        self.assertFalse(self.files(self.a)[file]["favorite"])
        for invalid in (None,"true",1,[]):
            self.assertEqual(self.action(self.a,"favorite",**key,favorite=invalid).status_code,400)
        self.assertEqual(self.action(self.b,"favorite",**key,favorite=True).status_code,400)
        self.assertEqual(self.action(self.a,"favorite",**{**key,"source":"fake"},favorite=True).status_code,400)
        self.action(self.a,"favorite",**key,favorite=True).raise_for_status()
        self.assertTrue(self.files(self.a)[file]["favorite"])
        self.assertEqual(self.files(self.b),{})
        self.action(self.a,"delete",**key).raise_for_status()
        self.assertNotIn(file,self.files(self.a))
        self.assertEqual(self.action(self.a,"favorite",**key,favorite=False).status_code,400)
        self.action(self.a,"trash-restore",**key,confirm=True).raise_for_status()
        self.assertTrue(self.files(self.a)[file]["favorite"])
        self.action(self.a,"favorite",**key,favorite=False).raise_for_status()
        self.assertFalse(self.files(self.a)[file]["favorite"])
        self.action(self.a,"favorite",**key,favorite=True).raise_for_status()
        self.action(self.a,"delete",**key).raise_for_status()
        self.action(self.a,"trash-delete",**key,confirm=True).raise_for_status()
        self.assertNotIn(file,self.files(self.a))
        for owner_db in self.root.glob("*.sqlite3"):
            if owner_db.name!="accounts.sqlite3" and self._has_favorites(owner_db):
                with closing(storage.connect(owner_db)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM space_favorites WHERE id=?",(file,)).fetchone()[0],0)

        blob=self.a.post("/api/attachments",content=b"fixture",headers={"X-File-Name":"hidden.txt","X-Chat-Upload":"1"}).json()
        reply=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Check","attachments":[blob]}).json()
        key={"id":blob["blobId"],"source":"uploaded"}
        self.action(self.a,"favorite",**key,favorite=True).raise_for_status()
        cid=reply["threadId"]
        def con(action,**fields):return self.a.post("/api/conversations",json={"action":action,"id":cid,**fields})
        con("lock",locked=True).raise_for_status()
        self.assertNotIn(key["id"],self.files(self.a))
        self.assertEqual(self.action(self.a,"favorite",**key,favorite=True).status_code,400)
        con("lock",locked=False).raise_for_status()
        self.assertTrue(self.files(self.a)[key["id"]]["favorite"])
        con("delete",trashOriginFiles=True).raise_for_status()
        self.assertIn(key["id"],self.files(self.a),"Favorited file must be preserved when trashing exclusive chat origins")
    def _has_favorites(self,path):
        with closing(storage.connect(path)) as db:
            return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='space_favorites'").fetchone())
    def test_local_libsql_favorite_restart_expiry_and_reset(self):
        try:
            import libsql
        except ImportError:self.skipTest("Pinned local libsql driver not installed.")
        from unittest.mock import patch
        from app import Chat
        from backend.model import MockAdapter
        from backend.workspace_api import space
        dbpath=self.root/"favorite-libsql.db"
        def connect(p):
            c=storage.Connection(libsql.connect(database=str(p)))
            c.execute("PRAGMA foreign_keys=ON")
            return c
        with patch.object(storage,"connect",connect),patch.object(storage,"remote_enabled",return_value=True):
            chat=Chat(dbpath,MockAdapter())
            fid=space(chat,{"action":"create","name":"native.txt","text":"Driver fixture"})["id"]
            key={"source":"generated","id":fid}
            space(chat,{"action":"favorite",**key,"favorite":True})
            reopened=Chat(dbpath,MockAdapter())
            self.assertTrue(space(reopened,{"action":"list"})["files"][0]["favorite"])
            space(reopened,{"action":"delete",**key})
            with closing(connect(dbpath)) as db,db:
                file_trash.purge_expired(db,datetime.now(timezone.utc)+timedelta(days=31))
                self.assertEqual(db.execute("SELECT count(*) FROM space_favorites").fetchone()[0],0)
            other=space(reopened,{"action":"create","name":"reset.txt","text":"Reset fixture"})["id"]
            space(reopened,{"action":"favorite","id":other,"favorite":True})
            with closing(connect(dbpath)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM space_favorites").fetchone()[0],1)
            # Exercise the actual assistant reset via the same method used by the endpoint.
            reopened.state.change({"action":"delete","confirmation":"DELETE"})
            with closing(connect(dbpath)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM space_favorites").fetchone()[0],0)
