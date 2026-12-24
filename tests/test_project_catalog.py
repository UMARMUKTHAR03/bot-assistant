"""Synthetic owner-isolated HTTP and rollback tests for signed-in Projects/Space."""
import sqlite3
import unittest
from unittest.mock import patch

from tests import test_accounts
from backend import projects, storage


class ProjectCatalogTests(unittest.TestCase):
    # Reuse the real hosted session fixture without duplicating its test cases.
    setUp = test_accounts.HostedTests.setUp
    client = test_accounts.HostedTests.client
    signup = test_accounts.HostedTests.signup
    def post(self, client, action, **data):
        return client.post("/api/conversations", json={"action": action, **data})

    def catalog(self, client):
        return client.get("/api/conversations").json()["projects"]

    def test_project_lifecycle(self):
        self.signup(self.a, "Alice")
        self.signup(self.b, "Bob")
        self.assertEqual(self.catalog(self.a), [])
        result = self.post(self.a, "project-create", name="Empty")
        self.assertEqual(result.status_code, 200, result.text)
        entry = result.json()["projects"][0]
        self.assertEqual(self.catalog(self.a), [entry])
        self.assertEqual(self.catalog(self.b), [])
        self.assertEqual(self.post(self.b, "project-rename", id=entry["id"], name="Stolen").status_code, 400)
        self.assertEqual(self.post(self.b, "project-delete", id=entry["id"], confirm=True).status_code, 400)
        result = self.a.post("/api/chat", json={"threadId": "__draft__", "draftProject": "Empty", "draftProjectId":entry["id"], "message": "Hello"})
        self.assertEqual(result.status_code, 200, result.text)
        cid = result.json()["threadId"]
        self.assertEqual(next(x for x in result.json()["conversations"] if x["id"] == cid)["space"], "Empty")
        self.assertEqual(self.post(self.b, "move", id=cid, space="Stolen").status_code, 400)
        self.assertEqual(self.catalog(self.b), [])
        self.post(self.a, "archive", id=cid, archived=True).raise_for_status()
        self.post(self.a, "project-create", name="Other").raise_for_status()
        self.assertEqual(self.post(self.a, "project-rename", id=entry["id"], name="Other").status_code, 400)
        renamed = self.post(self.a, "project-rename", id=entry["id"], name="Renamed")
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(next(x for x in renamed.json()["projects"] if x["id"] == entry["id"])["name"], "Renamed")
        self.assertEqual(next(x for x in renamed.json()["conversations"] if x["id"] == cid)["space"], "Renamed")
        self.assertEqual(self.post(self.a, "project-delete", id=entry["id"]).status_code, 400)
        deleted=self.post(self.a, "project-delete", id=entry["id"], confirm=True)
        self.assertEqual(deleted.status_code, 200, deleted.text)
        conv = next(x for x in deleted.json()["conversations"] if x["id"] == cid)
        self.assertEqual(conv["space"], "General")
        self.assertTrue(conv["archived"])
        self.assertEqual(len(self.a.get("/api/history",params={"thread":cid}).json()["messages"]), 2)
        self.assertEqual(self.a.post("/api/chat",json={"threadId":"__draft__","draftProject":"Renamed","message":"Hello"}).status_code,409)
        self.post(self.a, "project-create", name="Renamed").raise_for_status()
        self.assertEqual(self.post(self.a,"move",id=cid,space="Renamed",projectId=entry["id"]).status_code,400)
        self.assertEqual(self.post(self.a,"create",space="Renamed",projectId=entry["id"]).status_code,400)
        self.assertEqual(self.a.post("/api/chat",json={"threadId":"__draft__","draftProject":"Renamed","draftProjectId":entry["id"],"message":"Hello"}).status_code,409)
        self.assertEqual(self.catalog(self.b), [])

    def test_project_appearance_persists_and_validates(self):
        self.signup(self.a, "Alice")
        self.signup(self.b, "Bob")
        self.assertEqual(self.post(self.a,"project-create",name="Bad",icon="javascript:alert(1)").status_code,400)
        self.assertEqual(self.post(self.a,"project-create",name="Bad",color={}).status_code,400)
        self.assertEqual(self.post(self.a,"project-create",name="general",icon="bulb",color="blue").status_code,400)
        result=self.post(self.a,"project-create",name="  Learning  plan  ",icon="bulb",color="purple")
        self.assertEqual(result.status_code,200,result.text)
        project=result.json()["projects"][0]
        pid=project["id"]
        self.assertEqual((project["name"],project["icon"],project["color"]),("Learning plan","bulb","purple"))
        self.assertEqual(self.catalog(self.a),[project])
        self.assertEqual(self.catalog(self.b),[])
        self.assertEqual(self.post(self.b,"project-rename",id=pid,name="Stolen",icon="site",color="rose").status_code,400)
        self.assertEqual(self.post(self.a,"project-create",name="Learning plan").status_code,400)
        self.assertEqual(self.post(self.a,"project-rename",id=pid,name="Changed",icon=[]).status_code,400)
        self.assertEqual(self.catalog(self.a),[project])
        updated=self.post(self.a,"project-rename",id=pid,name="Learning plan",icon="site",color="amber")
        updated.raise_for_status()
        self.assertEqual((self.catalog(self.a)[0]["icon"],self.catalog(self.a)[0]["color"]),("site","amber"))
        self.post(self.a,"project-rename",id=pid,name="Renamed").raise_for_status()
        self.assertEqual((self.catalog(self.a)[0]["name"],self.catalog(self.a)[0]["icon"],self.catalog(self.a)[0]["color"]),("Renamed","site","amber"))
        self.assertEqual(self.catalog(self.b),[])

    def test_project_appearance_schema_defaults_and_restart(self):
        from app import Chat
        from backend.model import MockAdapter
        path=self.root/"legacy-project-appearance.sqlite3"
        state=Chat(path,MockAdapter()).state
        state.create_conversation(space="Old")
        project=projects.list_projects(state)[0]
        with sqlite3.connect(path) as db:
            db.execute("ALTER TABLE chat_projects DROP COLUMN icon")
            db.execute("ALTER TABLE chat_projects DROP COLUMN color")
        state=Chat(path,MockAdapter()).state
        migrated=projects.list_projects(state)[0]
        self.assertEqual((migrated["id"],migrated["icon"],migrated["color"]),(project["id"],"space","neutral"))
        projects.mutate(state,"project-rename",{"id":project["id"],"name":"Old","icon":"images","color":"green"})
        restarted=Chat(path,MockAdapter()).state
        self.assertEqual((projects.list_projects(restarted)[0]["icon"],projects.list_projects(restarted)[0]["color"]),("images","green"))

    def test_library_actual_bytes_and_owner_boundary(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        def space(client, action, **data):
            return client.post("/api/workspace", json={"action":action, **data})
        space(self.a,"folder",folder="Notes").raise_for_status()
        created=space(self.a,"create",name="sample.txt",text="Sample test content",folder="Notes")
        self.assertEqual(created.status_code,200,created.text)
        fid=created.json()["id"]
        key=dict(id=fid,source="generated")
        self.assertEqual(space(self.b,"download",**key).status_code,400)
        self.assertEqual(space(self.b,"delete",**key).status_code,400)
        self.assertEqual(space(self.a,"preview",**key).json()["text"],"Sample test content")
        space(self.a,"rename",name="renamed.txt",**key).raise_for_status()
        item=space(self.a,"list").json()["files"][0]
        self.assertEqual((item["name"],item["folder"]),("renamed.txt","Notes"))
        raw=self.a.get(item["url"]).content
        self.assertEqual(raw,b"Sample test content")
        response=self.a.post("/api/attachments",content=raw,headers={"X-File-Name":"renamed.txt"})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["content"],"Sample test content")
        space(self.a,"delete",**key).raise_for_status()
        self.assertEqual(self.a.get(item["url"]).status_code,404)

    def test_atomic_project_rename_rollback_remote_wrapper(self):
        from app import Chat
        from backend.model import MockAdapter
        path=self.root/"projects.sqlite3"
        state=Chat(path,MockAdapter()).state
        c=state.create_conversation(space="Old")
        catalog=projects.list_projects(state)
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TRIGGER fail_project BEFORE UPDATE OF space ON conversations
                          BEGIN SELECT RAISE(ABORT,'fixture rollback'); END""")
        with patch.object(storage,"connect",side_effect=lambda path: storage.Connection(sqlite3.connect(path))):
            with self.assertRaises(sqlite3.IntegrityError):
                projects.mutate(state,"project-rename",{"id":catalog[0]["id"],"name":"New"})
            self.assertEqual(projects.list_projects(state),catalog)
            self.assertEqual(next(x for x in state.list_conversations() if x["id"]==c["id"])["space"],"Old")
        restarted=Chat(path,MockAdapter()).state
        self.assertEqual(projects.list_projects(restarted),catalog)
