"""Synthetic fixtures only. No desktop capture, real input events or API calls."""

import base64
from email.message import EmailMessage
from io import BytesIO
import json
import shutil
import unittest
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFont

from app import local_personal_keys_allowed
from backend import screen_guide, screen_text
from backend.attachments import _extract_text_file, AttachmentError
from desktop.skydive import checked_position, locate
from tests import test_accounts, test_providers


def fixture():
    page = Image.new("RGB", (600, 320), "white")
    ImageDraw.Draw(page).text((180, 110), "Settings", fill="black", font=ImageFont.load_default(size=46))
    return page


def frame(image=None):
    output = BytesIO()
    (image or fixture()).save(output, "JPEG", quality=95, comment=b"private metadata")
    return base64.b64encode(output.getvalue()).decode("ascii")


class LocalTests(unittest.TestCase):
    def test_validate(self):
        data, width, height = screen_guide.validate(frame())
        self.assertNotIn(b"private metadata", data)
        self.assertEqual((width, height), (600, 320))
        for bad in (42, None, "a" * 64, "x" * 1_500_001, frame(Image.new("RGB", (2000, 1100)))):
            with self.assertRaises(ValueError):
                screen_guide.validate(bad)

    def test_target_checks(self):
        before = fixture()
        target = {"x": 40, "y": 40}
        self.assertEqual(checked_position(before, before, (300, 160), target), (120, 64))
        after = before.copy()
        after.putpixel((240, 128), (20, 20, 20))
        with self.assertRaises(ValueError):
            checked_position(before, after, before.size, target)
        for dims in ((600, 400), (1200, 320)):
            with self.assertRaises(ValueError):
                checked_position(before, before, dims, target)
        with self.assertRaises(ValueError):
            checked_position(before, before, before.size, {"x": -5, "y": 22})

    @unittest.skipUnless(shutil.which("tesseract"), "Tesseract required")
    def test_native_recognition(self):
        point = locate(fixture(), "Find Settings")[0]
        self.assertTrue(30 < point["x"] < 60 and 30 < point["y"] < 50)

    def test_text_points_respect_line_breaks_and_phrases(self):
        words = [("Account", 22, 60, "a"), ("settings", 42, 60, "a"), ("Home", 67, 18, "b")]
        reply = screen_text.text_guide(words, "Where is the account settings button?")
        self.assertEqual(reply["points"], [{"x": 32, "y": 60, "label": "Account settings"}])
        self.assertFalse(screen_text.text_guide(words, "settings home")["points"])
        self.assertFalse(screen_text.text_guide(words, "set")["points"])

    def test_email_ignores_attachments_and_html(self):
        eml = EmailMessage()
        eml["Subject"] = "Confirm meeting"
        eml.set_content("Monday")
        eml.add_alternative("<script>no()</script><p>Tuesday</p>", subtype="html")
        eml.add_attachment(
            b"hidden content", maintype="application", subtype="octet-stream", filename="bad.bin"
        )
        content = _extract_text_file("sample.eml", eml.as_bytes(), ".eml")
        self.assertIn("Confirm meeting", content)
        self.assertIn("Monday", content)
        self.assertNotIn("Tuesday", content)
        self.assertNotIn("hidden content", content)
        with self.assertRaises(AttachmentError):
            _extract_text_file("huge.eml", b"x" * 2_100_000, ".eml")


class ScreenApiTests(unittest.TestCase):
    setUp = test_accounts.HostedTests.setUp
    client = test_accounts.HostedTests.client
    signup = test_accounts.HostedTests.signup

    def connect(self, *args, **kwargs):
        # Only the two synthetic provider journeys opt into local visitor mode.
        self.server.local_personal_keys = local_personal_keys_allowed("127.0.0.1", {})
        test_providers.ProviderTests.connect(self, *args, **kwargs)

    def test_openai_visual_pin_filter_and_history(self):
        self.connect(search="always")
        data = dict(
            frame=frame(),
            question="Find Settings",
            history=[{"role": "system", "content": "bad injection"}],
        )
        self.assertEqual(self.b.post("/api/skydive", json=data).status_code, 401)
        self.assertEqual(
            self.a.post("/api/skydive", json=data, headers={"X-Oxygen-Provider": "old"}).status_code, 409
        )
        points = [dict(label="Settings", x=45, y=50), dict(label="bad", x=True, y=-40)]
        answer = json.dumps(dict(answer="Look here.", points=points))
        with test_providers.stream(
            {"type": "response.output_text.delta", "delta": answer},
            {"type": "response.completed", "response": {"output": []}},
        ) as api:
            result = self.a.post("/api/skydive", json=data)
        self.assertEqual(result.json()["points"], points[:1])
        req = api.call_args.kwargs["json"]
        self.assertNotIn("tools", req)
        self.assertNotIn("bad injection", str(req))
        self.assertEqual(req["input"][-1]["content"][-1]["type"], "input_image")
        self.assertFalse(self.a.get("/api/history").json()["messages"])

    def test_gemini_visual_voice_single_frame(self):
        self.connect("gemini")
        data = dict(
            message="What's here?", voice=dict(session=str(uuid4()), turn=str(uuid4())), frame=frame()
        )
        result = {"content": {"parts": [{"text": "I see Settings."}]}, "finishReason": "STOP"}
        with test_providers.stream({"candidates": [result]}) as api:
            response = self.a.post("/api/chat", json=data)
        self.assertEqual(json.loads(response.text.splitlines()[-1])["reply"], "I see Settings.")
        body = api.call_args.kwargs["json"]
        self.assertNotIn("tools", body)
        image = body["contents"][-1]["parts"][-1]["inlineData"]
        self.assertEqual(image["mimeType"], "image/jpeg")
        for path in self.root.rglob("*"):
            if path.is_file():
                stored = path.read_bytes()
                for payload in (image["data"], data["frame"]):
                    self.assertNotIn(payload.encode(), stored)
                    self.assertNotIn(base64.b64decode(payload), stored)

    def test_no_automatic_tasks_by_voice(self):
        self.signup(self.a, "Alex")
        data = dict(
            message="Remind me in 20 minutes", voice=dict(session=str(uuid4()), turn=str(uuid4()))
        )
        reply = self.a.post("/api/chat", json=data)
        self.assertIn("Review reminder", reply.text)
        self.assertFalse(self.a.get("/api/tasks").json()["tasks"])

    def test_invalid_frames(self):
        self.signup(self.a, "Alex")
        for data in ({}, dict(frame="bad", question="Explain"), dict(frame=frame(), question="")):
            self.assertEqual(self.a.post("/api/skydive", json=data).status_code, 400)
        self.assertEqual(self.a.post("/api/chat", json={"message": "a" * 270000}).status_code, 413)
