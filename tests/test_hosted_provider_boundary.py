"""Hosted credential UI/route boundary; isolated local requests, no real provider or user."""
import unittest
from pathlib import Path
from unittest.mock import patch
from app import local_personal_keys_allowed
from tests import test_accounts

class RuntimeSelection(unittest.TestCase):
    def test_operator_only_environment_is_explicit_in_compose(self):
        root=Path(__file__).resolve().parents[1]
        compose=(root/"compose.yaml").read_text()
        example=(root/".env.example").read_text()
        self.assertIn("BOT_PROVIDER: ${BOT_PROVIDER:-ollama}",compose)
        for variable in ("BOT_OPENAI_API_KEY","BOT_OPENAI_MODEL","BOT_OPENAI_BASE_URL","BOT_GEMINI_API_KEY","BOT_GEMINI_MODEL"):
            self.assertIn(f"{variable}: ${{{variable}:-}}",compose)
            self.assertIn(variable+"=\n",example)
        self.assertIn('127.0.0.1:3000:3000',compose)
        self.assertFalse(local_personal_keys_allowed("0.0.0.0",{"BOT_ORIGIN":"https://oxygen.example","BOT_PROVIDER":"openai","BOT_OPENAI_API_KEY":"fixture-only"}))

    def test_private_native_and_loopback_compose(self):
        self.assertTrue(local_personal_keys_allowed("127.0.0.1", {}))
        self.assertTrue(local_personal_keys_allowed("0.0.0.0", {"BOT_ORIGIN":"http://127.0.0.1:3000"}))

    def test_public_bind_or_runtime_markers_disable_personal_keys(self):
        for bind, env in [
            ("0.0.0.0", {}),
            ("127.0.0.1", {"BOT_ORIGIN":"https://oxygen.example"}),
            ("127.0.0.1", {"BOT_ORIGIN":"invalid"}),
            ("127.0.0.1", {"RENDER":"true","BOT_ORIGIN":"http://127.0.0.1:8000"}),
            ("127.0.0.1", {"OXYGEN_UNIFIED_ENTRY":"pilot"}),
        ]:
            with self.subTest(bind=bind,env=env):self.assertFalse(local_personal_keys_allowed(bind,env))

class HostedBoundary(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def test_hosted_signed_in_shows_no_key_form_and_rejects_connection(self):
        self.signup(self.a,"demo")
        # Unconfigured test server fails closed, even though the request is from localhost.
        with patch.object(self.accounts.providers,"change") as connect:
            response=self.a.post("/api/provider",json={"action":"discover","provider":"openai","key":"local-fixture-only"})
            self.assertEqual(response.status_code,403);connect.assert_not_called()
        page=self.a.get("/")
        self.assertEqual(page.status_code,200)
        self.assertIn("Hosted model",page.text)
        self.assertNotIn('id="settings-form"',page.text)
        for field in ("cfg-openai-key","cfg-gemini-key","cfg-search-key","cfg-slack-url"):
            self.assertNotIn(field,page.text)
        self.assertIn("connect-src 'self';",page.headers["content-security-policy"])
        self.assertNotIn("api.github.com",page.headers["content-security-policy"])
        self.assertEqual(self.a.post("/api/settings",json={"openai_api_key":"synthetic-only"}).status_code,400)

    def test_local_account_has_local_settings_and_connector_network_policy(self):
        self.server.local_personal_keys=local_personal_keys_allowed("127.0.0.1",{})
        self.signup(self.a,"demo")
        page=self.a.get("/")
        self.assertIn('id="settings-form"',page.text)
        self.assertIn('id="cfg-openai-key"',page.text)
        self.assertIn("api.github.com",page.headers["content-security-policy"])
        self.assertNotIn("Hosted model",page.text)
