"""No live provider credentials, paid requests or public signups."""
import json
import secrets
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from backend import providers, research
from app import local_personal_keys_allowed
from backend.model import ModelError
from tests import test_accounts


def stream(*events):
    body = "".join("data: " + json.dumps(event) + "\n\n" for event in events)
    return patch(
        "backend.providers.httpx.stream", return_value=FakeResponse(body))


class FakeResponse(httpx.Response):
    def __init__(self, body):
        super().__init__(200, text=body)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class ProviderTests(unittest.TestCase):
    def setUp(self):
        test_accounts.HostedTests.setUp(self)
        # These are genuine positive-path tests for the local account-mode adapter.
        self.server.local_personal_keys = local_personal_keys_allowed("127.0.0.1", {})

    client = test_accounts.HostedTests.client
    signup = test_accounts.HostedTests.signup

    def connect(self, provider="openai", search="auto", speech=""):
        self.fields = self.signup(self.a, "alex")
        self.secret = secrets.token_urlsafe()
        if provider == "openai":
            data = {"data":[{"id":"gpt-4.1-mini"},{"id":"tts-1"},{"id":"gpt-image-1"}]}
        else:
            data = {"models":[{"name":"models/gemini-2.5-flash","supportedGenerationMethods":["generateContent"]},
                              {"name":"models/gemini-embedding-001","supportedGenerationMethods":["embedContent"]}]}
        with patch("backend.providers.httpx.get", return_value=httpx.Response(200,json=data)) as get:
            response = self.a.post("/api/provider", json={"action":"discover","provider":provider,"key":self.secret})
            self.assertNotIn(self.secret, response.text)
            self.assertNotIn(self.secret, get.call_args.args[0])
            self.assertFalse(get.call_args.kwargs["follow_redirects"])
            self.assertIn(self.secret, str(get.call_args.kwargs["headers"]))
        pending = response.json()["pending"]
        self.assertEqual(len(pending["models"]), 1)
        action = dict(action="connect", revision=pending["revision"],model="unlisted",search=search,speech=speech)
        self.assertEqual(self.a.post("/api/provider",json=action).status_code,400)
        action["model"] = pending["models"][0]
        result = self.a.post("/api/provider",json=action)
        self.assertNotIn(self.secret,result.text)
        self.personal = result.json()["personal"]
        self.a.headers["X-Oxygen-Provider"] = self.personal["revision"]

    def test_login_isolation_no_key_storage_disconnect_and_expiry(self):
        self.connect()
        self.assertEqual(self.a.get("/api/status").json()["personal"], self.personal)
        self.assertNotIn(self.secret, self.a.get("/api/settings").text)
        self.assertNotIn(self.secret, repr(self.accounts.providers.entries))
        self.assertEqual(self.b.post("/auth/login",json=self.fields).status_code,200)
        self.assertNotIn("personal",self.b.get("/api/status").json())
        for path in ("chat","tts","transcribe","transcribe/preview"):
            self.assertEqual(self.a.post("/api/"+path,headers={"X-Oxygen-Provider":"stale"},json={}).status_code,409)
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(self.secret.encode(),path.read_bytes())
        self.assertEqual(self.a.post("/api/provider",json=dict(action="disconnect")).json(),{"personal":None})
        self.assertFalse(self.accounts.providers.entries)
        self.assertEqual(self.a.post("/api/chat",json={"message":"hi"}).status_code,409)

    def test_openai_search_requires_citation_in_call_and_retains_it(self):
        self.connect()
        session = str(uuid4())
        body = dict(message="Latest news",voice=dict(session=session,turn=str(uuid4())))
        link = dict(type="url_citation",title="A report",url="https://example.org/report")
        with stream({"type":"response.output_text.delta","delta":"Checked."},
                    {"type":"response.completed","response":{"output":[{"content":[{"annotations":[link,link]}]}]}}) as api:
            response = self.a.post("/api/chat",json=body)
        last = json.loads(response.text.splitlines()[-1])
        self.assertEqual(last["reply"], "Checked.")
        self.assertEqual([s["url"] for s in last["sources"]], [link["url"]])
        self.assertEqual(self.a.get("/api/calls/"+session).json()["messages"][-1]["sources"],last["sources"])
        self.assertEqual(api.call_args.args[1],providers.OPENAI+"/responses")
        req = api.call_args.kwargs["json"]
        self.assertEqual(req["tools"],[{"type":"web_search"}])
        self.assertIn("live voice call",req["instructions"])
        self.assertNotIn("no live sources",req["instructions"])
        self.assertFalse(req["store"])

    def test_gemini_grounds_search_and_keeps_key_out_of_url(self):
        self.connect("gemini")
        result = {"content":{"parts":[{"text":"Private reasoning","thought":True},{"text":"Summary"}]},
                  "groundingMetadata":{"groundingChunks":[{"web":{"title":"Site","uri":"https://example.org/"}}]},
                  "finishReason":"STOP"}
        with stream({"candidates":[result]}) as api:
            response = self.a.post("/api/chat",json={"message":"Search online: a question"})
        answer = response.json()["messages"][-1]
        self.assertEqual(answer["content"],"Summary")
        self.assertEqual(answer["sources"][0]["publisher"],"example.org")
        self.assertEqual(api.call_args.kwargs["json"]["tools"],[{"google_search":{}}])
        self.assertNotIn(self.secret,api.call_args.args[1])
        self.assertEqual(api.call_args.kwargs["headers"]["x-goog-api-key"],self.secret)
        self.a.post("/auth/logout")
        self.assertFalse(self.accounts.providers.entries)

    def test_uncited_web_answer_never_streamed(self):
        self.connect(search="always")
        with stream({"type":"response.output_text.delta","delta":"Unverified claim"},
                    {"type":"response.completed","response":{"output":[]}}):
            response = self.a.post("/api/chat",json={"message":"What happened?","stream":True})
        self.assertNotIn("Unverified claim",response.text)
        self.assertIn(providers.UNVERIFIED,response.text)

    def test_offline_switch_disables_search_speech_is_opt_in(self):
        self.connect(search="off",speech="nova")
        self.assertTrue(self.a.get("/api/mic").json()["cloud"])
        with patch("backend.providers.httpx.stream") as api:
            resp = self.a.post("/api/chat",json={"message":"Latest news"})
            self.assertIn("Web search is off",resp.text)
            api.assert_not_called()
        with patch("backend.tts_engine.httpx.post",return_value=httpx.Response(200,content=b"A"*500)) as tts:
            result = self.a.post("/api/tts",json={"text":"Hello."})
            self.assertEqual(result.status_code,200)
            self.assertEqual(tts.call_args.args[0],providers.OPENAI+"/audio/speech")
            self.assertEqual(tts.call_args.kwargs["json"]["voice"],"nova")
        change = dict(action="update",revision=self.personal["revision"],model=self.personal["model"],search="auto")
        new = self.a.post("/api/provider",json=change).json()["personal"]
        self.assertNotEqual(new["revision"],self.personal["revision"])
        self.assertFalse(new["speech"])

    def test_provider_errors_and_invalid_sources(self):
        with patch("backend.providers.httpx.get",return_value=httpx.Response(401,text="private")):
            with self.assertRaisesRegex(ModelError,"Authorization failed"):
                providers.discover("openai",secrets.token_urlsafe())
        with self.assertRaises(ValueError):
            providers.discover("https://user-selected.example",secrets.token_urlsafe())
        links = []
        for url in ("javascript:alert(1)","https://test@example.com","file:///private","https://["):
            providers.add_source(links,url,"link")
        self.assertEqual(links,[])

    def test_public_install_assets_and_private_workspace(self):
        manifest = self.a.get("/manifest.webmanifest").json()
        self.assertEqual(manifest["display"],"standalone")
        self.assertEqual(manifest["name"],"ChatTPG — TOD")
        self.assertEqual(manifest["short_name"],"ChatTPG")
        self.assertEqual(manifest["shortcuts"][1],{"name":"TOD","url":"/?thread=dot"})
        self.assertEqual(manifest["background_color"],"#ffffff")
        self.assertEqual(manifest["theme_color"],"#ffffff")
        for icon in manifest["icons"]:
            self.assertEqual(self.a.get(icon["src"]).headers["content-type"],"image/png")
        self.assertEqual(self.a.get("/sw.js").status_code,200)
        self.assertEqual(self.a.get("/api/status").status_code,401)
        self.assertEqual(self.a.post("/api/provider",json={}).status_code,401)


class WeatherTests(unittest.TestCase):
    def test_measured_response_only_when_current(self):
        place = {"results":[dict(latitude=13,longitude=80,name="Chennai",country="India")]}
        data = {"current":dict(time=int(time.time()),temperature_2m=32,apparent_temperature=34,
                                wind_speed_10m=8,relative_humidity_2m=60)}
        for stale in (False,True):
            if stale:
                data["current"]["time"] -= 7200
            with patch("backend.research._public_read",side_effect=[json.dumps(place),json.dumps(data)]) as get:
                answer = research.find_sources("weather","What's the weather in Chennai today?")
                self.assertIn("name=Chennai",get.call_args_list[0].args[0])
            if stale:
                self.assertFalse(answer)
            else:
                self.assertIn("32°C",answer[0]["detail"])
                self.assertEqual(answer[0]["publisher"],"Open-Meteo")

    def test_search_intent(self):
        for question in ("Weather in Mumbai","Latest news","Gold price in Chennai","Who won the final?","Search for trees"):
            self.assertTrue(research.topic_for(question),question)
        self.assertIsNone(research.topic_for("How are you today?"))
        self.assertEqual(research.current_weather("Weather tomorrow in Mumbai"),[])

    def test_reference_rate_validates_pair_and_withholds_amount(self):
        date = time.strftime("%Y-%m-%d",time.gmtime())
        raw = json.dumps(dict(date=date,base="USD",quote="INR",rate=82.314))
        with patch("backend.research._public_read",return_value=raw) as read:
            question = "Convert 25 USD to INR"
            result = research.find_sources(research.topic_for(question), question)
            self.assertIn("2,057.8500 INR",result[0]["detail"])
            self.assertNotIn("25",read.call_args.args[0])
            self.assertFalse(research.currency_rate("INR to USD"))
            self.assertFalse(research.currency_rate("10,000 USD to INR"))
            self.assertFalse(research.currency_rate("USD to INR last month"))
