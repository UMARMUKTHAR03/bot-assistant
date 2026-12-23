"""Local unit tests for isolated guest feature validators & disabled-by-default adapter."""
import base64
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "guest/public-text-backend"))
import guest_features as gf  # noqa: E402

PNG_1X1_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


class GuestFeaturesTests(unittest.TestCase):
    def test_disabled_adapter_fails_honestly(self):
        adapter = gf.DisabledGuestFeatures()
        for fn, args in (
            (adapter.generate_image, ({"prompt": "cat", "aspectRatio": "square"},)),
            (adapter.process_file, ("notes.txt", "text/plain", 12)),
            (adapter.search, ({"query": "oxygen"},)),
            (adapter.deep_research, ({"query": "oxygen"},)),
        ):
            with self.assertRaises(gf.GuestFeatureError) as ctx:
                fn(*args)
            self.assertEqual(ctx.exception.status, 503)

    def test_image_validation(self):
        req = gf.validate_image_request({"prompt": "  sunrise  ", "aspectRatio": "landscape"})
        self.assertEqual(req, {"prompt": "sunrise", "aspectRatio": "landscape"})
        with self.assertRaises(gf.GuestFeatureError):
            gf.validate_image_request({"prompt": "   "})
        with self.assertRaises(gf.GuestFeatureError):
            gf.validate_image_request({"prompt": "ok", "aspectRatio": "banner"})
        ok = gf.validate_image_response({"mimeType": "image/png", "dataBase64": PNG_1X1_B64, "isFixture": True})
        self.assertTrue(ok["isFixture"])
        self.assertGreater(ok["bytes"], 0)
        with self.assertRaises(gf.GuestFeatureError):
            gf.validate_image_response({"mimeType": "image/svg+xml", "dataBase64": base64.b64encode(b"<svg/>").decode()})
        with self.assertRaises(gf.GuestFeatureError):
            gf.validate_image_response({"mimeType": "image/png", "dataBase64": "not-base64!!!"})

    def test_file_validation(self):
        meta = gf.validate_file_upload_meta("report.md", "text/markdown", 1024)
        self.assertEqual(meta["extension"], ".md")
        for name, mime, size in (
            ("../secret.txt", "text/plain", 10),
            ("virus.exe", "application/octet-stream", 10),
            ("huge.txt", "text/plain", gf.MAX_FILE_BYTES + 1),
            ("empty.txt", "text/plain", 0),
        ):
            with self.assertRaises(gf.GuestFeatureError):
                gf.validate_file_upload_meta(name, mime, size)

    def test_search_and_sources_validation(self):
        self.assertEqual(gf.validate_search_query({"query": "  weather "}), "weather")
        with self.assertRaises(gf.GuestFeatureError):
            gf.validate_search_query({"query": ""})
        sources = gf.validate_sources([{"title": "Docs", "url": "https://example.com/docs", "snippet": "Info"}])
        self.assertEqual(len(sources), 1)
        for bad_url in ("http://example.com", "javascript:alert(1)", "https://user:pass@example.com"):
            with self.assertRaises(gf.GuestFeatureError):
                gf.validate_sources([{"title": "Bad", "url": bad_url}])


if __name__ == "__main__":
    unittest.main()
