"""Browser security and takeover tests. No live external service required."""
import os
import unittest
from unittest.mock import patch

from backend.browser_agent import DotBrowserManager, check_public, public_ipv4, validate_http_url


class BrowserPolicyTests(unittest.TestCase):
    def test_hosted_explicit_origin_only(self):
        with patch.dict(os.environ, BOT_HOSTED="1"):
            browser = DotBrowserManager()
        for url in ("http://127.0.0.1/", "https://localhost/", "https://[::1]/",
                    "https://example.com@localhost/", "https://example.com.evil.test/",
                    "http://github.com/", "https://github.com:444/", "file:///etc/hosts",
                    "javascript:alert(1)", "data:text/html,hello", "https://169.254.169.254/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                browser.navigate(url)
        self.assertFalse(browser.status()["active"])
        self.assertEqual(check_public(validate_http_url("github.com/owner/project")),
                         "https://github.com/owner/project")
        self.assertEqual(validate_http_url("a & b"), "https://www.bing.com/search?q=a+%26+b")

    def test_private_and_mixed_dns_answers_blocked(self):
        for address in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.1.1", "0.0.0.0"):
            answers = [(2, 1, 6, "", ("8.8.8.8", 443)), (2, 1, 6, "", (address, 443))]
            with self.subTest(address=address), patch("socket.getaddrinfo", return_value=answers), self.assertRaises(ValueError):
                public_ipv4("example.com")

    def test_hosted_reading_rejects_input_even_with_takeover(self):
        with patch.dict(os.environ,BOT_HOSTED="1"):
            browser=DotBrowserManager()
        browser.set_control("user")
        for action,payload in (("type",{"text":"fixture"}), ("key",{"key":"Backspace"}), ("key",{"key":"Control+a"})):
            with self.subTest(action=action),self.assertRaisesRegex(ValueError,"Hosted reading mode"):
                browser.interact(action,payload)
        self.assertFalse(browser.status()["active"])
        self.assertIsNone(browser._thread)

    def test_backend_ownership_and_isolation(self):
        browser = DotBrowserManager()
        other = DotBrowserManager()
        self.addCleanup(browser.close)
        browser.set_control("user")
        self.assertFalse(browser.status()["active"])
        self.assertEqual(browser.status()["control"], "user")
        self.assertEqual(other.status()["control"], "dot")
        self.assertFalse(other.status()["active"])
        with self.assertRaisesRegex(ValueError, "Return control"):
            browser.navigate("https://example.com")
        with self.assertRaisesRegex(ValueError, "Return control"):
            browser.evidence("Summarize the current browser page.")
        self.assertIsNone(browser.evidence("How do I open a browser tab?"))
        browser.set_control("dot")
        for action in ("click", "type", "key", "scroll", "back", "forward", "reload"):
            with self.subTest(action=action), self.assertRaisesRegex(ValueError, "Take over"):
                browser.interact(action, {})
        self.assertIsNone(browser._thread)
        browser.set_control("user")
        browser.close()
        self.assertEqual(browser.status()["control"], "dot")
        self.assertFalse(browser.status()["active"])
        self.assertEqual(browser.cached_screenshot(), b"")
