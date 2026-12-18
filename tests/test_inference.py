import io
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from backend.arithmetic import numeric_answer
from backend.model import HybridRouterAdapter, OllamaAdapter, ReplyCancelled, prepare_prompt, vision_inputs
from backend.research import find_sources, topic_for


class InferenceTests(unittest.TestCase):
    def test_arithmetic_and_streaming(self):
        router = HybridRouterAdapter("test", lambda: {})
        updates = []
        message = {"role": "user", "content": "What is 19 plus 8? Answer only the number."}
        self.assertEqual(router.reply([message], progress=updates.append), "27")
        self.assertEqual(updates[0]["fragment"], "27")
        with self.assertRaises(ReplyCancelled):
            router.reply([message], cancelled=lambda: True)
        self.assertEqual(numeric_answer("Calculate -2.5 times (1 plus 0.2)"), "-3")
        self.assertEqual(numeric_answer("1.9 minus 1.8"), "0.1")
        self.assertEqual(numeric_answer("2^10"), "1024")
        self.assertEqual(numeric_answer("6 divided by 0"), "Division by zero is undefined.")
        for text in ["What happened in 2024?", "2026-12-17", "9**99999999", "open('test')", "Explain 2 + 3"]:
            self.assertIsNone(numeric_answer(text))

    @patch.dict(os.environ, {"BOT_HOSTED": "1", "BOT_PROVIDER": "ollama", "BOT_MODELS": "allowed:v1"})
    def test_hosted_ignores_client_endpoints_and_models(self):
        router = HybridRouterAdapter("allowed:v1", lambda: {
            "provider": "openai", "openai_base_url": "https://invalid.example",
            "openai_api_key": "client", "ollama_model": "other:v1"
        })
        adapter, config = router._active()
        self.assertIsInstance(adapter, OllamaAdapter)
        self.assertEqual(adapter.name, "allowed:v1")
        self.assertNotEqual(config["openai_api_key"], "client")

    def test_thinking_payload(self):
        adapter = OllamaAdapter("local", reasoning="thinking")
        with patch.object(adapter, "status", return_value={"capabilities": ["thinking"]}), \
             patch.object(adapter, "_request", return_value={"message": {"content": "OK"}}) as request:
            self.assertEqual(adapter.reply([{"role": "user", "content": "hello"}]), "OK")
            self.assertTrue(request.call_args.args[2]["think"])

    def test_vision_scoped_to_database(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            img = io.BytesIO()
            Image.new("RGB", (16, 16), (255, 0, 0)).save(img, "PNG")
            path = Path(tmp) / "tenant.sqlite3"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE attachment_blobs (id TEXT, mime_type TEXT, data BLOB)")
                db.execute("INSERT INTO attachment_blobs VALUES ('abc', 'image/png', ?)", (img.getvalue(),))
            images = vision_inputs(path, [{"name": "a.png", "blobId": "abc"}])
            self.assertTrue(images[0].startswith("/9j/"))

    def test_deep_search_retrieval_and_prompt(self):
        query = "Deep research: photosynthesis"
        first = {"title": "First", "url": "https://example.org/a", "detail": "A"}
        second = {"title": "Second", "url": "https://example.org/b", "detail": "B"}
        self.assertEqual(topic_for(query), "deep")
        with patch("backend.research.search_wikipedia", return_value=[first]), \
             patch("backend.research.search_openalex", return_value=[second]), \
             patch("backend.research.search_configured_web", return_value=[first]):
            articles = find_sources("deep", query)
        self.assertEqual(articles, [first, second])
        prompt, *_ = prepare_prompt([{"role": "user", "content": query}], articles=articles)
        self.assertIn('"sourceId": 2', prompt[-1]["content"])
        self.assertNotIn("example.org", prompt[-1]["content"])


if __name__ == "__main__":
    unittest.main()
