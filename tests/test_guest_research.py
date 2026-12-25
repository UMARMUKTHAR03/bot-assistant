"""Only loopback and injected providers. No network services, credentials or user data."""
import http.client
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"guest/public-text-backend"))
from guest_api import GuestAPI
from guest_features import GuestFeatureError
from guest_research import evidence_brief, interpret, modes, validate_run
from server import Limits


def row(n):
    return {"url":f"https://example.org/{n}","title":f"Title {n}","snippet":f"Visible evidence {n}."}


class Search:
    def __init__(self, fail=False): self.calls=[];self.fail=fail
    def search(self,data):
        self.calls.append(data)
        if self.fail and len(self.calls)==2: raise GuestFeatureError("private diagnostic",503)
        return {"sources":[row(1)] if len(self.calls)==1 else [dict(row(1),url=row(1)["url"]+"#anchor")]+[row(i) for i in range(2,6)]}


class Model:
    def __init__(self, finding=None):
        self.finding=finding if finding is not None else {"id":2,"quote":"evidence 2","interpretation":"Unverified sample"}
        self.calls=[]
    def complete(self,rows,turn,emit):
        self.calls.append(rows)
        return {"reply":json.dumps({"findings":[self.finding]})}


class ResearchTests(unittest.TestCase):
    def brief(self,s,m=None,yes=False,charge=lambda:0,quota=None):
        return evidence_brief("question",yes,search=s,provider=m,charge_next=charge,
                              chat_quota=quota or Limits(),peer="fixture")

    def test_modes_types_and_no_extras(self):
        self.assertEqual(modes({},False),(False,False))
        opts={"OXYGEN_GUEST_RESEARCH":"brief","OXYGEN_GUEST_RESEARCH_SYNTHESIS":"groq-snippets",
              "OXYGEN_GROQ_FREE_PLAN_REVIEWED":"1"}
        self.assertEqual(modes(opts,True),(True,True))
        for e,on in ((opts,False),(dict(opts,OXYGEN_GROQ_FREE_PLAN_REVIEWED="0"),True),
                     (dict(opts,OXYGEN_GUEST_RESEARCH=""),True)):
            with self.assertRaises(ValueError):modes(e,on)
        for req in ({"query":"A"},{"query":"A","synthesize":1},{"query":"A","synthesize":False,"files":[]},
                    {"query":"a"*301,"synthesize":False}):
            with self.assertRaises(ValueError):validate_run(req)

    def test_two_pass_dedup_bound_and_no_unapproved_model(self):
        m,s=Model(),Search()
        result=self.brief(s,m)
        self.assertFalse(m.calls);self.assertEqual(result["passes"],2)
        self.assertEqual(s.calls,[{"query":"question"},{"query":"question primary sources"}])
        self.assertEqual([r["id"] for r in result["sources"]],list(range(1,6)))
        self.assertEqual(result["findings"],[])

    def test_partial_errors_and_quota(self):
        for s,charge,reason in ((Search(True),lambda:0,"unavailable"),(Search(),lambda:7,"quota")):
            result=self.brief(s,charge=charge)
            self.assertEqual((result["passes"],result["partial"],len(result["sources"])),(1,reason,1))
            self.assertNotIn("diagnostic",json.dumps(result))
        class Empty:
            def search(self,_):return {"sources":[]}
        m=Model();out=self.brief(Empty(),m,True)
        self.assertFalse(m.calls);self.assertEqual(out["interpretation"],"no-excerpts")

    def test_model_input_and_quote_validation(self):
        m=Model()
        out=self.brief(Search(),m,True)
        self.assertEqual(out["interpretation"],"unverified")
        rows,=m.calls
        self.assertEqual([r["role"] for r in rows],["system","user"])
        packet=json.loads(rows[-1]["content"])
        self.assertEqual(set(packet),{"question","excerpts"})
        self.assertTrue(all(set(x)=={"id","snippet"} for x in packet["excerpts"]))
        for changes in ({"id":True},{"id":8},{"id":"2"},{"quote":"invented text"},{"quote":"evidence 1"},{"url":"fake"}):
            bad=Model(dict(m.finding,**changes));out=self.brief(Search(),bad,True)
            self.assertEqual((out["interpretation"],out["findings"]),("unavailable",[]))
            self.assertEqual(len(out["sources"]),5)

    def test_truncated_interpretation_keeps_sources_without_claiming_completion(self):
        class Capped(Model):
            def complete(self,rows,turn,emit):
                return {**super().complete(rows,turn,emit),"truncated":True}
        out=self.brief(Search(),Capped(),True)
        self.assertEqual((out["interpretation"],out["findings"]),("unavailable",[]))
        self.assertEqual(len(out["sources"]),5)

    def test_model_uses_shared_quota(self):
        m=Model();quota=Limits(day=1)
        self.assertFalse(quota.charge("already"))
        out=self.brief(Search(),m,True,quota=quota)
        self.assertEqual(out["interpretation"],"limited");self.assertFalse(m.calls)

    def test_route_disabled_shared_quota_and_origin(self):
        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                if not api.handle(self):self.send_error(404)
            def log_message(self,*_):pass
        with ThreadingHTTPServer(("127.0.0.1",0),H) as server:
            host,port=server.server_address;origin=f"http://{host}:{port}"
            s=Search();api=GuestAPI(origin,local_test=True,search=s)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            def post(path,data,org=origin):
                c=http.client.HTTPConnection(host,port,timeout=2)
                try:
                    c.request("POST","/v1/"+path,json.dumps(data),{"Content-Type":"application/json","Origin":org})
                    r=c.getresponse();return r.status,json.loads(r.read())
                finally:c.close()
            try:
                req={"query":"q","synthesize":False}
                self.assertEqual(post("research",req)[0],503)
                api.research=True
                self.assertEqual(post("research",req,"https://wrong.test")[0],403)
                self.assertEqual(post("research",dict(req,synthesize=True))[0],400)
                self.assertFalse(s.calls)
                self.assertEqual(post("research",req)[0],200)
                self.assertEqual(len(s.calls),2)
                self.assertEqual(post("search",{"query":"q"})[0],200)
                self.assertEqual(post("research",req)[0],429)
                self.assertEqual(len(s.calls),3)
            finally:server.shutdown()
