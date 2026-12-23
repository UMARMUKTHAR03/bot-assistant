"""Typed global search, exact-result revalidation, current-owner and lock boundaries."""
import base64
import io
import sqlite3
import unittest
from PIL import Image
from tests import test_accounts


class ContentSearchTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def search(self,client,q,category="all"):
        r=client.post("/api/conversations",json={"action":"global-search","query":q,"category":category})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def resolve(self,client,kind,item,source=None):
        return client.post("/api/conversations",json={"action":"search-result","kind":kind,"id":item,"source":source})
    def action(self,client,action,**fields):
        return client.post("/api/conversations",json={"action":action,**fields})
    def space(self,client,action,**fields):
        return client.post("/api/workspace",json={"action":action,**fields})
    def project(self,client,name):
        r=self.action(client,"project-create",name=name)
        return next(p["id"] for p in r.json()["projects"] if p["name"]==name)
    def test_typed_results_and_exact_stale_privacy(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        ap=self.project(self.a,"Fixture Straße project")
        bp=self.project(self.b,"Fixture secret project")
        fa=self.space(self.a,"create",name="Fixture Straße.txt",text="PRIVATE_TEXT_NOT_FILENAME").json()["id"]
        fb=self.space(self.b,"create",name="Fixture secret.txt",text="Bob").json()["id"]
        png=io.BytesIO();Image.new("RGB",(2,2),"red").save(png,format="PNG")
        im=self.space(self.a,"upload",name="Fixture image.png",data=base64.b64encode(png.getvalue()).decode()).json()["id"]
        chat=self.action(self.a,"create",title="Fixture archived chat").json()["created"]["id"]
        self.action(self.a,"archive",id=chat,archived=True).raise_for_status()
        all_a=self.search(self.a,"FIXTURE")
        self.assertEqual({p["id"] for p in all_a["projects"]},{ap})
        self.assertEqual({f["id"] for f in all_a["files"]},{fa,im})
        self.assertEqual({c["id"] for c in all_a["results"]},{chat})
        self.assertTrue(all_a["results"][0]["archived"])
        self.assertEqual({p["id"] for p in self.search(self.b,"fixture")["projects"]},{bp})
        self.assertEqual({f["id"] for f in self.search(self.b,"fixture")["files"]},{fb})
        self.assertEqual([f["id"] for f in self.search(self.a,"STRASSE","files")["files"]],[fa])
        self.assertEqual([p["id"] for p in self.search(self.a,"STRASSE","projects")["projects"]],[ap])
        self.assertEqual([f["id"] for f in self.search(self.a,"fixture","images")["files"]],[im])
        self.assertEqual(self.search(self.a,"PRIVATE_TEXT_NOT_FILENAME","files")["files"],[])
        self.assertEqual(self.resolve(self.b,"file",fa,"generated").status_code,400)
        self.assertEqual(self.resolve(self.b,"project",ap).status_code,400)
        self.assertEqual(self.resolve(self.b,"chat",chat).status_code,400)
        resolved=self.resolve(self.a,"file",fa,"generated").json()
        self.assertEqual(resolved["name"],"Fixture Straße.txt")
        self.assertNotIn("text",resolved)
        self.assertEqual(self.resolve(self.a,"project",ap).json()["id"],ap)
        self.action(self.a,"lock",id=chat,locked=True).raise_for_status()
        self.assertEqual(self.search(self.a,"fixture","chats")["results"],[])
        self.assertEqual(self.resolve(self.a,"chat",chat).status_code,400)
        self.action(self.a,"lock",id=chat,locked=False).raise_for_status()
        self.action(self.a,"delete",id=chat).raise_for_status()
        self.assertEqual(self.resolve(self.a,"chat",chat).status_code,400)
        self.space(self.a,"delete",id=fa,source="generated").raise_for_status()
        self.assertEqual(self.resolve(self.a,"file",fa,"generated").status_code,400)
        self.assertEqual([f["id"] for f in self.search(self.a,"fixture","files")["files"]],[im])
        self.action(self.a,"project-delete",id=ap,confirm=True).raise_for_status()
        self.assertEqual(self.resolve(self.a,"project",ap).status_code,400)
        self.assertEqual(self.search(self.a,"fixture","projects")["projects"],[])

    def test_locked_file_discovery_preserves_independent_access(self):
        self.signup(self.a,"Alice")
        p=self.project(self.a,"Independent")
        def attach(name,known):
            headers={"X-File-Name":name}
            if known:headers["X-Chat-Upload"]="1"
            return self.a.post("/api/attachments",headers=headers,content=b"Synthetic").json()
        known=attach("Locked fixture new.txt",True)
        standalone=attach("Locked fixture independent.txt",False)
        legacy=attach("Locked fixture legacy.txt",False)
        # Emulate a pre-provenance legacy blob: searching must not newly expose it.
        account=next(iter(self.accounts.workspaces.values()))
        with sqlite3.connect(account.database) as db:
            db.execute("DELETE FROM chat_file_origins WHERE file_id=?",(legacy["blobId"],))
        thread=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Hello",
                           "attachments":[known,standalone,legacy]}).json()["threadId"]
        self.assertEqual(len(self.search(self.a,"locked fixture","files")["files"]),3)
        self.action(self.a,"lock",id=thread,locked=True).raise_for_status()
        self.assertEqual([f["id"] for f in self.search(self.a,"locked fixture","files")["files"]],[standalone["blobId"]])
        self.assertEqual(self.resolve(self.a,"file",known["blobId"],"uploaded").status_code,400)
        self.assertEqual(self.resolve(self.a,"file",legacy["blobId"],"uploaded").status_code,400)
        # Existing ambiguous library access is preserved, only new search hides it.
        self.assertEqual(self.a.get("/api/blobs/"+legacy["blobId"]).status_code,200)
        self.action(self.a,"lock",id=thread,locked=False).raise_for_status()
        self.space(self.a,"project-file-add",projectId=p,id=known["blobId"],source="uploaded").raise_for_status()
        self.action(self.a,"lock",id=thread,locked=True).raise_for_status()
        self.assertIn(known["blobId"],{f["id"] for f in self.search(self.a,"locked fixture","files")["files"]})
        self.assertEqual(self.resolve(self.a,"file",known["blobId"],"uploaded").status_code,200)
