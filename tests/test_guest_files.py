"""Tests for REAL stateless local guest file parsing (TXT, MD, CSV, JSON, PDF)
and the disabled-by-default /v1/files HTTP route in guest/public-text-backend/guest_api.py.
"""
import http.client
from contextlib import chdir
from tempfile import TemporaryDirectory
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "guest/public-text-backend"))
import guest_features as gf  # noqa: E402
import guest_files as gfiles  # noqa: E402
from guest_api import GuestAPI  # noqa: E402

# Minimal valid single-page PDF containing the literal text "Hello Oxygen PDF"
MINIMAL_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
    b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
    b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] "
    b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
    b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"
    b"5 0 obj << /Length 51 >> stream\n"
    b"BT /F1 12 Tf 20 100 Td (Hello Oxygen PDF) Tj ET\n"
    b"endstream endobj\n"
    b"xref\n0 6\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n"
    b"0000000115 00000 n \n0000000241 00000 n \n0000000310 00000 n \n"
    b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n411\n%%EOF\n"
)


class GuestFilesParserTests(unittest.TestCase):
    def test_txt_and_md_real_parsing(self):
        r = gfiles.parse_guest_file("hello.txt", "text/plain", b"Line 1\r\nLine 2\x07")
        self.assertEqual(r["text"], "Line 1\nLine 2")
        self.assertFalse(r["truncated"])
        md = gfiles.parse_guest_file("note.md", "text/markdown", "# Title\nBody".encode("utf-8"))
        self.assertEqual(md["extension"], ".md")
        self.assertIn("# Title", md["text"])

    def test_csv_real_parsing_and_row_limit(self):
        csv_bytes = "\n".join(f"a{i}, b{i}" for i in range(210)).encode("utf-8")
        r = gfiles.parse_guest_file("data.csv", "text/csv", csv_bytes)
        self.assertEqual(r["rowsRead"], gfiles.MAX_CSV_ROWS)
        self.assertTrue(r["truncated"])
        self.assertIn("a0, b0", r["text"])

    def test_json_real_parsing_and_malformed_and_depth(self):
        r = gfiles.parse_guest_file("cfg.json", "application/json", b'{"k":[1,2]}')
        self.assertIn('"k":', r["text"])
        with self.assertRaises(gf.GuestFeatureError):
            gfiles.parse_guest_file("bad.json", "application/json", b"{not valid json")
        deep = b"[" * 20 + b"1" + b"]" * 20
        with self.assertRaises(gf.GuestFeatureError):
            gfiles.parse_guest_file("deep.json", "application/json", deep)

    def test_pdf_real_parsing_and_invalid(self):
        r = gfiles.parse_guest_file("sample.pdf", "application/pdf", MINIMAL_PDF)
        self.assertEqual(r["pagesTotal"], 1)
        self.assertIn("Hello Oxygen PDF", r["text"])
        with self.assertRaises(gf.GuestFeatureError):
            gfiles.parse_guest_file("fake.pdf", "application/pdf", b"not a pdf")

    def test_successful_parses_leave_runtime_directory_empty(self):
        with TemporaryDirectory() as folder, chdir(folder):
            first = gfiles.parse_guest_file("temporary.txt", "text/plain", b"A single-use synthetic note")
            second = gfiles.parse_guest_file("other.pdf", "application/pdf", MINIMAL_PDF)
            self.assertEqual(first["text"], "A single-use synthetic note")
            self.assertNotIn(first["text"], second["text"])
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_invalid_oversized_empty_traversal_binary(self):
        for name, mime, raw, code in (
            ("empty.txt", "text/plain", b"", 400),
            ("big.txt", "text/plain", b"x" * (gf.MAX_FILE_BYTES + 1), 413),
            ("../evil.txt", "text/plain", b"hi", 400),
            ("bad.exe", "application/octet-stream", b"MZ", 400),
            ("bin.txt", "text/plain", b"abc\x00def", 400),
        ):
            with self.assertRaises(gf.GuestFeatureError) as ctx:
                gfiles.parse_guest_file(name, mime, raw)
            self.assertEqual(ctx.exception.status, code)

    def test_http_endpoint_disabled_by_default_and_enabled(self):
        api_ref = {}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                if api_ref["api"].handle(self):
                    return
                self.send_response(418)
                self.end_headers()

        with ThreadingHTTPServer(("127.0.0.1", 0), H) as srv:
            host = f"127.0.0.1:{srv.server_port}"
            origin = f"http://{host}"
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                def post(body, name, mime):
                    c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
                    c.request("POST", "/v1/files", body, {
                        "Host": host, "Origin": origin, "Content-Type": mime,
                        "Content-Length": str(len(body)), "X-Oxygen-Filename": name,
                    })
                    res = c.getresponse()
                    self.assertEqual(res.getheader("Cache-Control"), "no-store")
                    self.assertIsNone(res.getheader("Set-Cookie"))
                    out = res.status, json.loads(res.read())
                    c.close()
                    return out

                api_ref["api"] = GuestAPI(origin, files_enabled=False, local_test=True)
                self.assertEqual(post(b"hello", "a.txt", "text/plain")[0], 503)

                api_ref["api"] = GuestAPI(origin, files_enabled=True, local_test=True)
                st, data = post(MINIMAL_PDF, "sample.pdf", "application/pdf")
                self.assertEqual(st, 200)
                self.assertIn("Hello Oxygen PDF", data["text"])
                c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
                c.putrequest("POST", "/v1/files", skip_host=True)
                c.putheader("Host", host)
                c.putheader("Origin", origin)
                c.putheader("Content-Type", "text/plain")
                c.putheader("Content-Length", str(gf.MAX_FILE_BYTES + 1))
                c.putheader("X-Oxygen-Filename", "huge.txt")
                c.endheaders()
                res2 = c.getresponse()
                st2 = res2.status
                res2.read()
                c.close()
                self.assertEqual(st2, 413)
            finally:
                srv.shutdown()


if __name__ == "__main__":
    unittest.main()
