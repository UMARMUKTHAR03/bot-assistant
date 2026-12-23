import unittest
from backend.connectors import plugin_catalog

class ConnectorAvailability(unittest.TestCase):
    def voice(self,cfg,capabilities):
        return next(item for item in plugin_catalog(cfg,tts_caps=capabilities) if item["id"]=="voice_tts")

    def test_voice_without_engine_is_not_advertised(self):
        result=self.voice({}, {})
        self.assertFalse(result["connected"])
        self.assertIn("No speech engine", result["description"])
        self.assertFalse(self.voice({"tts_mode":"auto"},{"edgeTtsInstalled":True})["connected"])

    def test_voice_mode_matches_config_and_no_false_active_status(self):
        self.assertTrue(self.voice({"tts_mode":"local"},{"localLanguages":["en","ta"]})["connected"])
        self.assertFalse(self.voice({"tts_mode":"local"},{"openaiTtsReady":True})["connected"])
        self.assertFalse(self.voice({"tts_mode":"openai"},{"localLanguages":["en"]})["connected"])
        r=self.voice({"tts_mode":"openai"},{"openaiTtsReady":True})
        self.assertTrue(r["connected"])
        self.assertIn("configured",r["description"])
        self.assertNotIn("active",r["description"])
        self.assertTrue(self.voice({"tts_mode":"auto","allow_cloud_tts":True},{"edgeTtsInstalled":True})["connected"])
