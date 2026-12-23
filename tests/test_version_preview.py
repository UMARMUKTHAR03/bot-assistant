"""An owner can browse one edited prompt/reply without rewriting the active history."""
from unittest import TestCase
from tests import test_accounts


class VersionPreview(TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def test_reads_are_scoped_and_restoring_is_explicit(self):
        self.signup(self.a,"VersionOne");self.signup(self.b,"VersionTwo")
        def send(t,m,**kw):
            r=self.a.post("/api/chat",json=dict(threadId=t,message=m,**kw));r.raise_for_status();return r.json()
        start=send("__draft__","Original prompt")
        thread=start["threadId"];mid=start["messages"][0]["id"]
        send(thread,"Later tail is not part of this preview")
        send(thread,"Edited prompt",editMessageId=mid)
        def preview(v,owner=self.a,tid=thread):
            return owner.get("/api/messages/version-preview",params={"thread":tid,"message":mid,"version":v})
        def history():
            return self.a.get("/api/history",params={"thread":thread}).json()["messages"]
        def restore(v,active,tid=thread):
            return self.a.post("/api/messages/version",json=dict(threadId=tid,messageId=mid,version=v,expectedActive=active))
        before=history()
        self.assertEqual(before[0]["activeVersion"],2)
        r=preview(1);r.raise_for_status();self.assertEqual(r.headers["cache-control"],"no-store")
        data=r.json();self.assertEqual(set(data),{"prompt","reply","active","version","total","clipped"})
        self.assertEqual(data["prompt"],"Original prompt");self.assertEqual(data["reply"],"Mock reply: Original prompt")
        self.assertFalse(data["clipped"]);self.assertEqual(data["active"],2)
        self.assertEqual(preview(2).json()["prompt"],"Edited prompt")
        self.assertEqual(preview(3).status_code,400);self.assertEqual(preview("bad").status_code,400)
        self.assertEqual(preview(1,self.b).status_code,400);self.assertEqual(preview(1,tid="dot").status_code,400)
        self.assertEqual(restore(1,2,tid="unrelated").status_code,400)
        self.assertEqual(restore(1,1).status_code,400)
        self.assertEqual(history(),before)
        restore(1,2).raise_for_status()
        self.assertEqual(history()[0]["activeVersion"],1);self.assertEqual(history()[2:],before[2:])
        self.a.post("/api/conversations",json=dict(action="lock",id=thread,locked=True)).raise_for_status()
        self.assertEqual(preview(2).status_code,400);self.assertEqual(restore(2,1).status_code,400)
