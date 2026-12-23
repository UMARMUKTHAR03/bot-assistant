"""Explicit Library opens, owner isolation, metadata preservation and lock suppression."""
import unittest
from tests import test_accounts


class SpaceRecentTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def space(self,client,action,**fields):
        return client.post("/api/workspace",json={"action":action,**fields})
    def list(self,client):
        return {f["id"]:f for f in self.space(client,"list").json()["files"]}
    def test_recent_opens_are_not_modifications_or_cross_owner_suggestions(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        one=self.space(self.a,"create",name="one.txt",text="one").json()["id"]
        two=self.space(self.a,"create",name="two.txt",text="two").json()["id"]
        before=self.list(self.a)
        self.assertIsNone(before[one]["openedAt"])
        self.assertIsNone(before[two]["openedAt"])
        self.assertEqual(self.list(self.b),{})
        self.assertEqual(self.space(self.b,"preview",id=one).status_code,400)
        self.space(self.a,"preview",id=one).raise_for_status()
        self.space(self.a,"download",id=two).raise_for_status()
        after=self.list(self.a)
        self.assertTrue(after[two]["openedAt"]>after[one]["openedAt"])
        for fid in (one,two):
            self.assertEqual(after[fid]["modified"],before[fid]["modified"])
            self.assertEqual(after[fid]["createdAt"],before[fid]["createdAt"])
        self.space(self.a,"preview",id=one).raise_for_status()
        self.assertTrue(self.list(self.a)[one]["openedAt"]>after[two]["openedAt"])
        blob=self.a.post("/api/attachments",content=b"private fixture",headers={"X-File-Name":"secret.txt"}).json()
        bid=blob["blobId"]
        reply=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Hello","attachments":[blob]}).json()
        self.space(self.a,"preview",id=bid,source="uploaded").raise_for_status()
        self.assertIsNotNone(self.list(self.a)[bid]["openedAt"])
        self.a.post("/api/conversations",json={"action":"lock","id":reply["threadId"],"locked":True}).raise_for_status()
        self.assertIsNone(self.list(self.a)[bid]["openedAt"])
        self.a.post("/api/conversations",json={"action":"lock","id":reply["threadId"],"locked":False}).raise_for_status()
        self.assertIsNotNone(self.list(self.a)[bid]["openedAt"])
        self.space(self.a,"delete",id=one).raise_for_status()
        self.assertNotIn(one,self.list(self.a))
        self.assertEqual(self.list(self.b),{})
