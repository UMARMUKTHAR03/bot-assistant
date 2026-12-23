"""Verify opt-in startup using the actual guest adapters and no external credentials."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import textwrap
import unittest


class UnifiedRuntimeTest(unittest.TestCase):
    def test_pilot_imports_in_fresh_runtime(self):
        root = Path(__file__).resolve().parents[1]
        runner = textwrap.dedent("""
            import json, sys, types
            from pathlib import Path
            from backend.accounts import Accounts
            from backend.unified_runtime import configured_entry

            root, test_root = map(Path, sys.argv[1:])
            (test_root / "guest").mkdir()
            for name in ("guest/public-text-backend", "guest/unified-auth-ui"):
                (test_root / name).symlink_to(root / name, target_is_directory=True)
            dist = test_root / "public-preview-dist"
            (dist / "oxygen-app").mkdir(parents=True)
            (dist / "oxygen-app" / "index.html").write_text("<title>Fixture</title>")
            (dist / "single-host-manifest.json").write_text(json.dumps(["index.html"]))
            (dist / "native-firebase.bundle.mjs").write_text("/* fixture */")
            certificate = test_root / "dummy.json"
            certificate.write_text("{}")
            sdk = types.ModuleType("firebase_admin")
            sdk.auth = types.SimpleNamespace()
            sdk.credentials = types.SimpleNamespace(Certificate=lambda _: object())
            sdk.initialize_app = lambda *a, **k: object()
            sys.modules["firebase_admin"] = sdk
            accounts = Accounts(test_root / "data", lambda path: path)
            accounts.origin = "https://oxygen.example"
            env = {"OXYGEN_UNIFIED_ENTRY": "pilot", "BOT_EPHEMERAL": "1",
                   "OXYGEN_UNIFIED_ALLOW_DISPOSABLE": "1",
                   "OXYGEN_FIREBASE_PROJECT_ID": "oxygen-fixture",
                   "OXYGEN_FIREBASE_WEB_API_KEY": "AIza" + "x" * 35,
                   "OXYGEN_FIREBASE_WEB_APP_ID": "1:1234567890:web:abcdef123456",
                   "OXYGEN_FIREBASE_CREDENTIAL_FILE": str(certificate),
                   "OXYGEN_UNIFIED_FIREBASE_UID": "fixture-uid",
                   "OXYGEN_UNIFIED_TEST_EMAIL": "qa@example.org",
                   "OXYGEN_PUBLIC_GROQ_KEY": "guest_fixture_key_not_valid"}
            assert "groq_adapter" not in sys.modules
            entry = configured_entry(test_root, accounts, env)
            assert entry.guest_api.state.provider is not None
            assert entry.guest_api.state.mic is not None
            assert "/auth/firebase/login" in entry.pages
        """)
        with TemporaryDirectory() as tmp:
            p = subprocess.run([sys.executable, "-c", runner, str(root), tmp], cwd=root,
                               env={**os.environ, "PYTHONPATH": str(root)}, capture_output=True, text=True, timeout=12)
            self.assertEqual(p.returncode, 0, p.stderr)
