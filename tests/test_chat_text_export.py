"""Scoped, offline synthetic export checks through signed-in HTTP and remote-compatible SQL."""
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch
from backend import chat_export, storage
from tests import test_accounts


class TextExport(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def test_confirmed_export_private_current_text_only(self):
        def export(client,**opts):
            selection={"action":"export-text","scope":"all","includeArchived":False,"confirmed":True,**opts}
            return client.post("/api/conversations",json=selection)
        self.assertEqual(export(self.a).status_code,401)
        self.signup(self.a,"FirstOwner");self.signup(self.b,"OtherOwner")
        def create(client,text):
            r=client.post("/api/chat",json={"threadId":"__draft__","message":text});r.raise_for_status()
            return r.json()
        r=create(self.a,"Old prompt");cid=r["threadId"];mid=r["messages"][0]["id"]
        self.a.post("/api/chat",json={"threadId":cid,"message":"தமிழ் <b>literal</b>","editMessageId":mid}).raise_for_status()
        self.a.post("/api/conversations",json={"action":"rename","id":cid,"title":"Practice"}).raise_for_status()
        for text,action,item in (("secret locked","lock","locked"),("old archive","archive","archived")):
            other=create(self.a,text)["threadId"]
            self.a.post("/api/conversations",json={"action":action,"id":other,item:True}).raise_for_status()
        other_owner=create(self.b,"other owner secret")["threadId"]
        self.a.post("/api/chat",json={"threadId":"dot","message":"only dot"}).raise_for_status()
        self.a.post("/api/chat",json={"threadId":"__temp__","message":"only temp"}).raise_for_status()
        ws=next(v for v in self.accounts.workspaces.values() if any(t["id"]==cid for t in v.state.list_conversations()))
        with closing(sqlite3.connect(ws.database)) as db,db:
            db.execute("UPDATE messages SET created_at='2025-02-01T12:00:00+00:00',attachments=? WHERE thread_id=?", ('[{"name":"private.txt"}]',cid))
            db.execute("INSERT INTO messages(role,content,thread_id,voice_session) VALUES('assistant','voice-secret',?,'fixture')",(cid,))
        self.assertEqual(export(self.a,confirmed=False).status_code,400)
        for invalid in (dict(scope='bad'),dict(includeArchived="true"),dict(scope='all',threadId=cid),dict(fromDate='2025-02-30'),dict(fromDate='2025-02-02',toDate='2025-02-01')):
            self.assertEqual(export(self.a,**invalid).status_code,400)
        with patch.object(storage,"connect",side_effect=lambda p:storage.Connection(sqlite3.connect(p))):
            ok=export(self.a,scope='one',threadId=cid,fromDate='2025-02-01',toDate='2025-02-01')
            self.assertEqual(ok.status_code,200);self.assertEqual(ok.headers["cache-control"],"no-store")
            data=ok.json()
            self.assertEqual(data["messageCount"],2)
            self.assertEqual(data["conversations"],[{"title":"Practice","messages":[
                {"role":"user","text":"தமிழ் <b>literal</b>"},{"role":"assistant","text":"Mock reply: தமிழ் <b>literal</b>"}]}])
            self.assertEqual(export(self.a).json()["conversations"],data["conversations"])
            with_archived=export(self.a,includeArchived=True).json()["conversations"]
            self.assertEqual({t["title"] for t in with_archived},{"Practice","old archive"})
            self.assertEqual(export(self.a,scope='one',threadId=other_owner).status_code,400)
            self.assertEqual(export(self.b,scope='one',threadId=cid).status_code,400)
            self.assertEqual(export(self.a,scope='one',threadId=cid,fromDate='2025-02-02').status_code,400)
        for name in ('MAX_MESSAGES','MAX_TEXT_BYTES','MAX_CHATS'):
            with patch.object(chat_export,name,0):
                res=export(self.a);self.assertEqual(res.status_code,400);self.assertNotIn("conversations",res.json())
