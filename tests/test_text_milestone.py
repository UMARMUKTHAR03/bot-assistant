import http.client
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import docx
import pypdf
from PIL import Image

from app import ALLOWED_REACTIONS, HOST, Chat, Handler
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.files_gen import (
    FileGenerationBlocked,
    build_audio_from_text,
    build_docx_from_text,
    build_pdf_from_text,
    convert_image_to_pdf,
    convert_pdf_to_images,
    detect_file_action,
)
from backend.model import SYSTEM_MESSAGE, relevant_history
from backend import research


class ConversationRoutingTests(unittest.TestCase):
    def test_short_movie_followup_keeps_recent_turn_after_period_reply(self):
        history = [
            {"role": "user", "content": "Tell me about a Tamil movie scene"},
            {"role": "assistant", "content": "Which Tamil movie would you like to talk about."},
        ]
        kept = relevant_history([*history, {"role": "user", "content": "Vikram"}])
        self.assertEqual(kept, history)

    def test_standalone_greeting_drops_unrelated_prior_turns(self):
        history = [
            {"role": "user", "content": "Explain photosynthesis"},
            {"role": "assistant", "content": "Plants convert light into chemical energy."},
        ]
        kept = relevant_history([*history, {"role": "user", "content": "Hi"}])
        self.assertEqual(kept, [])

    def test_system_message_does_not_prime_repetitive_greeting_phrase(self):
        self.assertNotIn("saying you are doing well", SYSTEM_MESSAGE["content"].lower())
        self.assertIn("language", SYSTEM_MESSAGE["content"].lower())


class OnlineResearchMilestoneTests(unittest.TestCase):
    def test_evergreen_question_stays_local_even_when_research_enabled(self):
        with patch("backend.research.find_sources") as lookup:
            topic = research.topic_for("Why does the sky look blue? Explain in two simple sentences.")
        self.assertIsNone(topic)
        lookup.assert_not_called()

    def test_tamil_cricket_query_bridges_to_english_terms(self):
        self.assertEqual(research.topic_for("இன்றைய இந்தியா இங்கிலாந்து கிரிக்கெட் போட்டி"), "cricket")
        terms = research._tamil_to_english_terms(research.terms("இன்றைய இந்தியா இங்கிலாந்து கிரிக்கெட் போட்டி"))
        self.assertEqual(terms, {"india", "england"})

    def test_wikipedia_search_returns_dated_clean_sources(self):
        search_json = {
            "query": {
                "search": [
                    {
                        "title": "Vikram (2022 film)",
                        "snippet": "<span>Vikram</span> is a 2022 Indian Tamil-language action thriller.",
                        "timestamp": "2026-12-01T10:00:00Z",
                    }
                ]
            }
        }
        summary_json = {
            "extract": "Vikram is a 2022 Indian Tamil-language action thriller film written and directed by Lokesh Kanagaraj.",
            "timestamp": "2026-12-01T10:00:00Z",
            "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Vikram_(2022_film)"}},
        }

        def fake_wiki(host, path):
            if "w/api.php" in path:
                return search_json
            return summary_json

        with patch("backend.research._wiki_json", side_effect=fake_wiki):
            sources = research.search_wikipedia("Vikram 2022 Tamil movie")
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["url"], "https://en.wikipedia.org/wiki/Vikram_(2022_film)")
        self.assertIn("Lokesh Kanagaraj", sources[0]["detail"])
        self.assertNotIn("<span>", sources[0]["detail"])


class FileGenerationMilestoneTests(unittest.TestCase):
    def test_detect_file_action(self):
        self.assertEqual(detect_file_action("Create a PDF summary about photosynthesis"), "create_pdf")
        self.assertEqual(detect_file_action("Generate a Word document for this outline"), "create_docx")
        self.assertEqual(detect_file_action("Create an audio clip of this welcome message"), "create_audio")
        self.assertEqual(detect_file_action("Convert this image to PDF"), "image_to_pdf")
        self.assertEqual(detect_file_action("Convert this PDF to images"), "pdf_to_images")
        self.assertIsNone(detect_file_action("How do I convert an image to PDF?"))
        self.assertIsNone(detect_file_action("Why does the sky look blue?"))

    def test_multilingual_pdf_and_docx_creation_and_verification(self):
        sample = "# Multilingual Notes\n\n- **English**: Sky scattering.\n- **Tamil**: தமிழ் வணக்கம்.\n- **Hindi**: नमस्ते दुनिया।"
        pdf_name, pdf_mime, pdf_bytes = build_pdf_from_text("Notes", sample, "notes.pdf")
        self.assertEqual(pdf_name, "notes.pdf")
        self.assertEqual(pdf_mime, "application/pdf")
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        self.assertGreaterEqual(len(reader.pages), 1)
        extracted_pdf = "\n".join(page.extract_text() or "" for page in reader.pages)
        self.assertIn("Sky scattering", extracted_pdf)
        self.assertIn("தமிழ்", extracted_pdf)

        doc_name, doc_mime, doc_bytes = build_docx_from_text("Notes", sample, "notes.docx")
        self.assertEqual(doc_name, "notes.docx")
        self.assertIn("wordprocessingml.document", doc_mime)
        loaded = docx.Document(io.BytesIO(doc_bytes))
        joined = "\n".join(p.text for p in loaded.paragraphs)
        self.assertIn("தமிழ் வணக்கம்", joined)
        self.assertIn("नमस्ते दुनिया", joined)

    def test_audio_creation_english_succeeds_and_tamil_uses_available_voice(self):
        wav_name, wav_mime, wav_bytes = build_audio_from_text("Hello. Welcome to BOT ASSISTANT.", fmt="wav")
        self.assertEqual(wav_name, "speech.wav")
        self.assertEqual(wav_mime, "audio/wav")
        self.assertGreater(len(wav_bytes), 44)
        mp3_name, mp3_mime, mp3_bytes = build_audio_from_text("Testing local audio export.", fmt="mp3")
        self.assertEqual(mp3_name, "speech.mp3")
        self.assertEqual(mp3_mime, "audio/mpeg")
        self.assertGreater(len(mp3_bytes), 128)

        from backend.tts_engine import _local_languages
        if "ta" in _local_languages():
            self.assertGreater(len(build_audio_from_text("தமிழ் வணக்கம். இது சோதனை.")[2]), 44)
            return
        with self.assertRaises(FileGenerationBlocked) as ctx:
            build_audio_from_text("தமிழ் வணக்கம். இது சோதனை.", fmt="wav")
        self.assertIn("Tamil", str(ctx.exception))

    def test_image_to_pdf_and_pdf_to_images_roundtrip(self):
        buf = io.BytesIO()
        Image.new("RGB", (120, 80), (24, 96, 200)).save(buf, format="PNG")
        pdf_name, pdf_mime, pdf_bytes = convert_image_to_pdf("sample.png", buf.getvalue())
        self.assertEqual(pdf_name, "sample.pdf")
        self.assertEqual(pdf_mime, "application/pdf")
        pages = convert_pdf_to_images(pdf_name, pdf_bytes)
        self.assertEqual(len(pages), 1)
        img_name, img_mime, img_bytes = pages[0]
        self.assertTrue(img_name.endswith(".png"))
        self.assertEqual(img_mime, "image/png")
        with Image.open(io.BytesIO(img_bytes)) as rendered:
            self.assertGreater(rendered.width, 50)
            self.assertGreater(rendered.height, 50)


class FixedReplyAdapter:
    def __init__(self, reply_text="Generated **test** content\n- Tamil: தமிழ்\n- Hindi: नमस्ते"):
        self.reply_text = reply_text

    def is_available(self):
        return True

    def availability(self):
        return {"available": True}

    def reply(self, history, **options):
        return self.reply_text

    def recap(self, turns):
        return "Recap."


class HttpMilestoneIntegrationTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd()))
        self.db = Path(folder) / "milestone.sqlite3"
        self.chat = Chat(self.db, FixedReplyAdapter())
        handler = partial(Handler, chat=self.chat, transcriber=TranscriptionJobs(TestTranscriptionAdapter()))
        self.server = ThreadingHTTPServer((HOST, 0), handler)
        self.port = self.server.server_port
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def _request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(HOST, self.port, timeout=45)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, dict(resp.getheaders()), data
        finally:
            conn.close()

    def _post_json(self, path, payload):
        status, _, data = self._request(
            "POST",
            path,
            body=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        return status, json.loads(data.decode("utf-8"))

    def test_reactions_persist_and_generated_files_download_and_delete(self):
        status, chat_resp = self._post_json(
            "/api/chat",
            {"message": "Create a PDF note from this summary", "attachments": []},
        )
        self.assertEqual(status, 200)
        messages = chat_resp["messages"]
        self.assertEqual(len(messages), 2)
        assistant_msg = messages[1]
        self.assertEqual(len(assistant_msg["files"]), 1)
        file_meta = assistant_msg["files"][0]
        self.assertTrue(file_meta["name"].endswith(".pdf"))

        # Verify download endpoint & inline disposition parameter
        st, hdrs, pdf_data = self._request("GET", f"/api/files/{file_meta['id']}")
        self.assertEqual(st, 200)
        self.assertIn("attachment;", hdrs.get("Content-Disposition", ""))
        self.assertEqual(len(pypdf.PdfReader(io.BytesIO(pdf_data)).pages), 1)

        st_in, hdrs_in, _ = self._request("GET", f"/api/files/{file_meta['id']}?inline=1")
        self.assertEqual(st_in, 200)
        self.assertIn("inline;", hdrs_in.get("Content-Disposition", ""))

        # Toggle emoji reaction ON then OFF and verify DB persistence across reload
        msg_id = assistant_msg["id"]
        status, r1 = self._post_json("/api/reactions", {"messageId": msg_id, "emoji": ALLOWED_REACTIONS[0]})
        self.assertEqual(status, 200)
        self.assertEqual(r1["reactions"], [ALLOWED_REACTIONS[0]])

        reloaded = Chat(self.db, FixedReplyAdapter())
        self.assertEqual(reloaded.history()[1]["reactions"], [ALLOWED_REACTIONS[0]])

        status, r2 = self._post_json("/api/reactions", {"messageId": msg_id, "emoji": ALLOWED_REACTIONS[0]})
        self.assertEqual(r2["reactions"], [])

        # Delete conversation history wipes generated_files and attachment_blobs
        st_del, _ = self._post_json("/api/profile", {"action": "delete", "confirmation": "DELETE"})
        self.assertEqual(st_del, 200)
        self.assertEqual(self.chat.history(), [])
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM generated_files").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM attachment_blobs").fetchone()[0], 0)

    def test_upload_image_and_pdf_conversions_via_http(self):
        buf = io.BytesIO()
        Image.new("RGB", (80, 60), (180, 40, 40)).save(buf, format="PNG")
        st, _, raw = self._request(
            "POST",
            "/api/attachments",
            body=buf.getvalue(),
            headers={"Content-Type": "application/octet-stream", "X-File-Name": "photo.png"},
        )
        self.assertEqual(st, 200)
        att = json.loads(raw.decode("utf-8"))
        self.assertIn("blobId", att)

        _, chat_resp = self._post_json(
            "/api/chat",
            {"message": "Convert this image to PDF", "attachments": [att]},
        )
        pdf_file = chat_resp["messages"][-1]["files"][0]
        self.assertTrue(pdf_file["name"].endswith(".pdf"))

        # Upload that PDF and convert it to PNG images
        _, _, pdf_bytes = self._request("GET", f"/api/files/{pdf_file['id']}")
        _, _, raw_pdf = self._request(
            "POST",
            "/api/attachments",
            body=pdf_bytes,
            headers={"Content-Type": "application/octet-stream", "X-File-Name": "converted.pdf"},
        )
        pdf_att = json.loads(raw_pdf.decode("utf-8"))
        _, img_resp = self._post_json(
            "/api/chat",
            {"message": "Convert this PDF to images", "attachments": [pdf_att]},
        )
        png_files = img_resp["messages"][-1]["files"]
        self.assertEqual(len(png_files), 1)
        self.assertEqual(png_files[0]["mime"], "image/png")
