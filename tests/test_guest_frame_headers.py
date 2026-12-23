import io
import unittest
from unittest.mock import Mock

from backend.guest_static import GuestStatic, MIME


class GuestFrameHeaders(unittest.TestCase):
    def setUp(self):
        self.guest = GuestStatic.__new__(GuestStatic)
        self.html = b'<meta http-equiv="Content-Security-Policy" content="default-src self"><p>Guest</p>'
        self.script = b'const guest = true;'
        self.guest.assets = {
            "index.html": (MIME["html"], self.html),
            "guest.js": (MIME["js"], self.script),
        }

    def response(self, method, path):
        handler = Mock(command=method, path=path, wfile=io.BytesIO())
        self.assertTrue(self.guest.handle(handler))
        headers = dict(call.args for call in handler.send_header.call_args_list)
        return handler.send_response.call_args.args[0], headers, handler.wfile.getvalue()

    def test_html_framing_headers_keep_body_and_head_behavior(self):
        for path in ("/oxygen-app/", "/oxygen-app/index.html"):
            for method in ("GET", "HEAD"):
                with self.subTest(path=path, method=method):
                    status, headers, content = self.response(method, path)
                    self.assertEqual(status, 200)
                    self.assertEqual(headers["Content-Security-Policy"], "frame-ancestors 'none'")
                    self.assertEqual(headers["X-Frame-Options"], "DENY")
                    self.assertEqual(headers["Content-Length"], str(len(self.html)))
                    self.assertEqual(content, self.html if method == "GET" else b"")

    def test_fixed_redirect_assets_and_not_found_unchanged(self):
        cases = [
            ("/oxygen-app", 308, b""),
            ("/oxygen-app/guest.js", 200, self.script),
            ("/oxygen-app/missing.js", 404, b"Guest asset not found.\n"),
        ]
        for path, expected, body in cases:
            for method in ("GET", "HEAD"):
                with self.subTest(path=path, method=method):
                    status, headers, content = self.response(method, path)
                    self.assertEqual(status, expected)
                    self.assertNotIn("Content-Security-Policy", headers)
                    self.assertNotIn("X-Frame-Options", headers)
                    self.assertEqual(headers["Content-Length"], str(len(body)))
                    self.assertEqual(content, body if method == "GET" else b"")
                    if status == 308:
                        self.assertEqual(headers["Location"], "/oxygen-app/")
