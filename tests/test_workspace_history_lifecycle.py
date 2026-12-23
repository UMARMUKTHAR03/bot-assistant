"""Saved history lifecycle through HTTP and the real remote-wrapper API, all data synthetic."""
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch
from backend import storage
from tests import test_accounts


class HistoryAPI(unittest.TestCase):
    setUp = test_accounts.HostedTests.setUp
    signup = test_accounts.HostedTests.signup
    client = test_accounts.HostedTests.client

    def cmd(self, actor, action, **kw):
        return actor.post("/api/conversations",json={"action":action,**kw})

    def test_entry_lifecycle_and_independent_branch(self):
        self.assertEqual(self.cmd(self.a,"search",query="fixture").status_code,401)
        self.signup(self.a,"CaseOne"); self.signup(self.b,"CaseTwo")
        def send(thread,text,**more):
            r=self.a.post("/api/chat",json={"threadId":thread,"message":text,**more})
            r.raise_for_status()
            return r.json()
        initial=send("__draft__","Fixture first")
        src=initial["threadId"]
        anchor=initial["messages"][-1]["id"]
        self.cmd(self.a,"rename",id=src,title="Original").raise_for_status()
        self.cmd(self.a,"move",id=src,space="School").raise_for_status()
        self.cmd(self.a,"pin",id=src,pinned=True).raise_for_status()
        send(src,"later Straßentest")
        # Direct remote adapter API (no registered local SQL functions or credentials).
        with patch.object(storage,"connect",side_effect=lambda path: storage.Connection(sqlite3.connect(path))):
            out=self.cmd(self.a,"search",query="STRASSENTEST").json()["results"]
            self.assertEqual([x["id"] for x in out],[src])
            self.assertEqual(self.cmd(self.b,"search",query="STRASSENTEST").json()["results"],[])
            self.assertEqual(self.cmd(self.b,"branch",id=src,replyId=anchor).status_code,400)
            self.cmd(self.a,"lock",id=src,locked=True).raise_for_status()
            self.assertEqual(self.cmd(self.a,"branch",id=src,replyId=anchor).status_code,400)
            self.assertEqual(self.cmd(self.a,"search",query="STRASSENTEST").json()["results"],[])
            self.cmd(self.a,"lock",id=src,locked=False).raise_for_status()
            r=self.cmd(self.a,"branch",id=src,replyId=anchor)
            r.raise_for_status(); branch=r.json()["id"]
        chats=self.a.get("/api/conversations").json()["conversations"]
        meta=next(c for c in chats if c["id"]==branch)
        self.assertEqual(meta["space"],"School")
        self.assertFalse(meta["pinned"])
        self.assertTrue(next(c for c in chats if c["id"]==src)["pinned"])
        def hist(t):return self.a.get("/api/history",params={"thread":t}).json()["messages"]
        branched=hist(branch); original=hist(src)
        self.assertEqual([m["content"] for m in branched],[m["content"] for m in original[:2]])
        self.assertFalse(set(m["id"] for m in branched)&set(m["id"] for m in original))
        self.assertEqual(self.cmd(self.a,"branch",id=branch,replyId=original[1]["id"]).status_code,400)
        self.assertEqual(self.cmd(self.a,"branch",id=src,replyId=original[0]["id"]).status_code,400)
        self.assertEqual(self.cmd(self.a,"branch",id="__temp__",replyId=anchor).status_code,400)
        send(branch,"only in the branch")
        self.assertEqual(hist(src),original)
        send(src,"revised first",editMessageId=original[0]["id"])
        self.assertEqual(hist(src)[0]["versionCount"],2)
        self.cmd(self.a,"archive",id=src,archived=True).raise_for_status()
        self.assertTrue(self.cmd(self.a,"search",query="STRASSENTEST").json()["results"][0]["archived"])
        self.cmd(self.a,"archive",id=src,archived=False).raise_for_status()
        self.cmd(self.a,"delete",id=src).raise_for_status()
        self.assertEqual(self.cmd(self.a,"search",query="STRASSENTEST").json()["results"],[])
        self.assertEqual(hist(branch)[0]["content"],"Fixture first")
        for workspace in self.accounts.workspaces.values():
            with closing(sqlite3.connect(workspace.database)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM message_versions WHERE thread_id=?",(src,)).fetchone()[0],0)

    def test_branch_includes_only_active_nonvoice_messages_and_caps_size(self):
        self.signup(self.a,"CaseThree")
        src=self.cmd(self.a,"create",title="Synthetic").json()["created"]["id"]
        ws=next(iter(self.accounts.workspaces.values()))
        with closing(sqlite3.connect(ws.database)) as db,db:
            db.execute("INSERT INTO messages(role,content,thread_id,voice_session) VALUES('user','call only',?,'fixture')",(src,))
            db.execute("INSERT INTO messages(role,content,thread_id) VALUES('user','visible',?)",(src,))
            anchor=db.execute("INSERT INTO messages(role,content,thread_id,sources) VALUES('assistant','answer',?,?)",(src,'[{"title":"Example","url":"https://example.test"}]')).lastrowid
        cid=self.cmd(self.a,"branch",id=src,replyId=anchor).json()["id"]
        entries=self.a.get("/api/history",params={"thread":cid}).json()["messages"]
        self.assertEqual([r["content"] for r in entries],["visible","answer"])
        self.assertEqual(entries[-1]["sources"][0]["title"],"Example")
        with closing(sqlite3.connect(ws.database)) as db,db:
            db.executemany("INSERT INTO messages(role,content,thread_id) VALUES('assistant','another',?)",[(src,)]*400)
            newest=db.execute("SELECT MAX(id) FROM messages").fetchone()[0]
        self.assertEqual(self.cmd(self.a,"branch",id=src,replyId=newest).status_code,400)
