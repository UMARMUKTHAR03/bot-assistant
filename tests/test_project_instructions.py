"""Owner/project instruction isolation through actual signed-in HTTP and model input."""
import sqlite3
import unittest
from unittest.mock import patch

from app import Chat
from backend import projects
from backend.model import MockAdapter
from tests import test_accounts


class ProjectInstructionTests(unittest.TestCase):
    setUp = test_accounts.HostedTests.setUp
    client = test_accounts.HostedTests.client
    signup = test_accounts.HostedTests.signup

    def act(self, client, action, **fields):
        return client.post("/api/conversations", json={"action": action, **fields})

    def create(self, client, name):
        r=self.act(client,"project-create",name=name)
        self.assertEqual(r.status_code,200,r.text)
        return next(p["id"] for p in r.json()["projects"] if p["name"]==name)

    def test_exact_project_input_owner_and_move_boundaries(self):
        self.signup(self.a,"Alice")
        self.signup(self.b,"Bob")
        a1=self.create(self.a,"A1")
        a2=self.create(self.a,"A2")
        b1=self.create(self.b,"A1")
        markers=("FIXTURE_ALPHA","FIXTURE_BETA","FIXTURE_OTHER_OWNER")
        for client,pid,marker in ((self.a,a1,markers[0]),(self.a,a2,markers[1]),(self.b,b1,markers[2])):
            r=self.act(client,"project-instructions",id=pid,instructions=marker,expectedInstructions="")
            self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.act(self.b,"project-instructions",id=a1,instructions="Overwrite").status_code,400)
        self.assertEqual(self.act(self.a,"project-instructions",id=a1,instructions="x"*4001).status_code,400)
        self.assertEqual(self.act(self.a,"project-instructions",id=a1,instructions="stale",expectedInstructions="").status_code,400)
        self.assertNotIn(markers[0],self.b.get("/api/conversations").text)

        seen=[]
        def capture(adapter,messages,**options):
            seen.append(options.get("instructions",""))
            return "Fixture response"
        def send(client,thread,expected=None,**extra):
            result=client.post("/api/chat",json={"threadId":thread,"message":"Explain sample","personalized":True,**extra})
            self.assertEqual(result.status_code,200,result.text)
            found=[marker for marker in markers if marker in seen[-1]]
            self.assertEqual(found,[expected] if expected else [])
            return result.json()["threadId"]
        with patch.object(MockAdapter,"reply",capture):
            cid=send(self.a,"__draft__",markers[0],draftProject="A1",draftProjectId=a1)
            send(self.a,cid,markers[0],draftProject="A2",draftProjectId=a2)
            send(self.a,"__draft__",markers[1],draftProject="A2",draftProjectId=a2)
            send(self.b,"__draft__",markers[2],draftProject="A1",draftProjectId=b1)
            send(self.a,"__temp__",draftProject="A1",draftProjectId=a1)
            send(self.a,"dot",draftProject="A1",draftProjectId=a1)
            send(self.a,"__draft__")
            self.act(self.a,"project-rename",id=a1,name="Renamed").raise_for_status()
            send(self.a,cid,markers[0])
            self.act(self.a,"move",id=cid,space="A2",projectId=a2).raise_for_status()
            send(self.a,cid,markers[1])
            self.act(self.a,"project-instructions",id=a2,instructions="",expectedInstructions=markers[1]).raise_for_status()
            send(self.a,cid)
            self.act(self.a,"project-delete",id=a1,confirm=True).raise_for_status()
            recreated=self.create(self.a,"Renamed")
            send(self.a,"__draft__",draftProject="Renamed",draftProjectId=recreated)
        self.assertNotIn(markers[0],self.a.get("/api/conversations").text)

    def test_midturn_membership_change_rejects_persistence(self):
        self.signup(self.a,"Alice")
        a=self.create(self.a,"A")
        b=self.create(self.a,"B")
        self.act(self.a,"project-instructions",id=a,instructions="Private fixture A").raise_for_status()
        created=self.act(self.a,"create",space="A",projectId=a).json()["created"]["id"]
        state=next(iter(self.accounts.workspaces.values())).state
        def move_during_reply(adapter,messages,**options):
            self.assertIn("Private fixture A",options["instructions"])
            state.update_conversation_meta(created,space="B",project_id=b)
            return "Fixture response from A"
        with patch.object(MockAdapter,"reply",move_during_reply):
            r=self.a.post("/api/chat",json={"threadId":created,"message":"Explain sample"})
        self.assertEqual(r.status_code,409,r.text)
        self.assertIn("changed",r.text)
        self.assertEqual(self.a.get("/api/history",params={"thread":created}).json()["messages"],[])

    def test_legacy_schema_migration_restart_and_data_delete(self):
        path=self.root/"legacy-instructions.sqlite3"
        state=Chat(path,MockAdapter()).state
        state.create_conversation(space="Legacy")
        project=projects.list_projects(state)[0]
        # Simulate the previous deployed catalog schema, keeping its stable ID.
        with sqlite3.connect(path) as db:
            db.execute("ALTER TABLE chat_projects DROP COLUMN instructions")
        state=Chat(path,MockAdapter()).state
        migrated=projects.list_projects(state)[0]
        self.assertEqual(migrated["id"],project["id"])
        self.assertEqual(migrated["instructions"],"")
        projects.mutate(state,"project-instructions",{"id":project["id"],"instructions":"Persisted fixture"})
        state=Chat(path,MockAdapter()).state
        self.assertEqual(projects.list_projects(state)[0]["instructions"],"Persisted fixture")
        state.change({"action":"delete","confirmation":"DELETE"})
        self.assertEqual(projects.list_projects(state),[])
