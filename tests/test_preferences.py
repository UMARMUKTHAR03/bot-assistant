"""Account settings must affect the actual model request and respect memory opt-out."""
import json
from pathlib import Path
import tempfile
import unittest

from app import Chat


class RecordingAdapter:
    def reply(self, messages, **kwargs):
        self.options = kwargs
        return "OK"


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd()))
        self.adapter = RecordingAdapter()
        self.chat = Chat(Path(folder) / "test.db", self.adapter)
        self.addCleanup(self.chat.browser.close)
        self.addCleanup(self.chat.scheduler.stop)

    def test_skill_and_memory_preferences(self):
        prefs = {"memory": False, "skills": [
            {"name": "Proof", "enabled": True, "instructions": "Check spelling."},
            {"name": "Coach", "enabled": False, "instructions": "Offer advice."},
        ]}
        state = self.chat.state
        state.update_config({"ui_prefs": json.dumps(prefs)})
        state.change_memory({"action": "save", "note": "I use Python"})
        self.chat.turn("Remember that my favorite Python editor is IDLE")
        self.assertFalse(self.adapter.options.get("memory"))
        self.assertEqual(self.adapter.options["instructions"], "Check spelling.")
        self.assertEqual(len(state.memories()), 1)
        prefs["memory"] = True
        state.update_config({"ui_prefs": json.dumps(prefs)})
        self.chat.turn("What about Python?")
        self.assertIn("I use Python", self.adapter.options["memory"])

    def test_invalid_preferences_rollback(self):
        state = self.chat.state
        with self.assertRaises(ValueError):
            state.update_config({"auto_memory": "0", "ui_prefs": '{"skills": [null]}'})
        self.assertEqual(state.get_config()["auto_memory"], "1")

    def test_temporary_personalization_preference_is_boolean(self):
        state = self.chat.state
        state.update_config({"ui_prefs": '{"temporaryPersonalized":true}'})
        self.assertIs(json.loads(state.get_config()["ui_prefs"])["temporaryPersonalized"], True)
        for invalid in ("true", 1, None, []):
            with self.assertRaises(ValueError):
                state.update_config({"ui_prefs": json.dumps({"temporaryPersonalized": invalid})})
        self.assertIs(json.loads(state.get_config()["ui_prefs"])["temporaryPersonalized"], True)

    def test_custom_instructions_toggle_retains_saved_text(self):
        state = self.chat.state
        state.change({"action":"instructions", "instructions":"Answer in short Tamil sentences."})
        self.chat.turn("Hello")
        self.assertIn("Answer in short Tamil sentences.", self.adapter.options["instructions"])
        state.update_config({"ui_prefs": '{"customInstructionsEnabled":false,"personality":"Brief"}'})
        self.chat.turn("Another question")
        self.assertNotIn("short Tamil sentences", self.adapter.options["instructions"])
        self.assertIn("Brief", self.adapter.options["instructions"])
        self.assertIn("short Tamil sentences", state.profile()["instructions"])
        state.update_config({"ui_prefs": '{"customInstructionsEnabled":true}'})
        self.chat.turn("Third question")
        self.assertIn("short Tamil sentences", self.adapter.options["instructions"])
        with self.assertRaises(ValueError):
            state.update_config({"ui_prefs": '{"customInstructionsEnabled":"false"}'})

    def test_characteristic_controls_reach_model_but_not_unpersonalized_temp(self):
        state = self.chat.state
        state.update_config({"ui_prefs": '{"warmth":"More","enthusiasm":"Less","structure":"More","emojis":"Less"}'})
        self.chat.turn("Hello")
        guidance = self.adapter.options["instructions"]
        for part in ("warmer", "understated", "headings and lists", "fewer emojis"):
            self.assertIn(part, guidance)
        self.chat.turn("Hello", thread_id="__temp__")
        self.assertEqual(self.adapter.options["instructions"], "")
        with self.assertRaises(ValueError):
            state.update_config({"ui_prefs": '{"warmth":"arbitrary instruction"}'})

    def test_partial_preference_updates_preserve_latest_privacy_choice(self):
        state = self.chat.state
        state.update_config({"ui_prefs_patch": {"temporaryPersonalized": True}})
        state.update_config({"ui_prefs_patch": {"temporaryPersonalized": False}})
        state.update_config({"ui_prefs_patch": {"warmth": "More"}})
        prefs = json.loads(state.get_config()["ui_prefs"])
        self.assertIs(prefs["temporaryPersonalized"], False)
        self.assertEqual(prefs["warmth"], "More")
        with self.assertRaises(ValueError):
            state.update_config({"ui_prefs_patch": {"temporaryPersonalized": "false"}})
        self.assertEqual(prefs, json.loads(state.get_config()["ui_prefs"]))

    def test_native_reference_preferences_are_validated_and_independent(self):
        state = self.chat.state
        state.update_config({"ui_prefs_patch": {"workspace": "Dot", "activityOrder": "recency",
                                                "voice": "Browser voice", "dotVoice": "Dot browser voice",
                                                "nickname": "Umar fixture"}})
        expected = json.loads(state.get_config()["ui_prefs"])
        self.assertEqual(expected["voice"], "Browser voice")
        self.assertEqual(expected["dotVoice"], "Dot browser voice")
        for key, values in (("workspace", ("Fake", None, 1)),
                            ("activityOrder", ("Fake", None, True)),
                            ("nickname", (None, True, "x"*41, "a\nb")),
                            ("dotVoice", ([], True, None, "x"*513, "hello\x00world"))):
            for value in values:
                with self.assertRaises(ValueError):
                    state.update_config({"ui_prefs_patch": {key: value}})
                self.assertEqual(json.loads(state.get_config()["ui_prefs"]), expected)
        state.update_config({"ui_prefs_patch": {"dotVoice": ""}})
        current = json.loads(state.get_config()["ui_prefs"])
        self.assertEqual(current["voice"], "Browser voice")
        self.assertEqual(current["dotVoice"], "")

    def test_independent_message_and_code_size_preferences(self):
        state = self.chat.state
        state.update_config({"ui_prefs_patch":{"messageSize":"Large"}})
        state.update_config({"ui_prefs_patch":{"codeSize":"Small"}})
        expected = json.loads(state.get_config()["ui_prefs"])
        self.assertEqual(expected, {"messageSize":"Large","codeSize":"Small"})
        for key in expected:
            for invalid in ("Huge", "", True, None, []):
                with self.assertRaises(ValueError):
                    state.update_config({"ui_prefs_patch":{key:invalid}})
                self.assertEqual(json.loads(state.get_config()["ui_prefs"]), expected)
        state.update_config({"ui_prefs_patch":{"messageSize":"Default","codeSize":"Default"}})
        self.assertEqual(json.loads(state.get_config()["ui_prefs"]), {"messageSize":"Default","codeSize":"Default"})

    def test_legacy_shared_voice_migrates_on_chat_voice_change(self):
        state = self.chat.state
        state.update_config({"ui_prefs": '{"voice":"Legacy voice"}'})
        state.update_config({"ui_prefs_patch":{"voice":"New chat voice"}})
        prefs = json.loads(state.get_config()["ui_prefs"])
        self.assertEqual(prefs["dotVoice"], "Legacy voice")
        self.assertEqual(prefs["voice"], "New chat voice")
        state.update_config({"ui_prefs_patch":{"dotVoice":""}})
        state.update_config({"ui_prefs_patch":{"voice":"Other chat voice"}})
        self.assertEqual(json.loads(state.get_config()["ui_prefs"])["dotVoice"], "")

    def test_avatar(self):
        state = self.chat.state
        profile = state.change({"action":"identity", "avatar":"bot-yellow", "name":"Aurora"})
        self.assertEqual(profile["avatar"], "bot-yellow")
        self.assertEqual(profile["name"], "Aurora")
