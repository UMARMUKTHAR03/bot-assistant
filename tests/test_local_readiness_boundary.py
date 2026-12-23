"""Native readiness must not bless hosted or unverified network exposure."""
import json
import os
import subprocess
import sys
import unittest
from argparse import Namespace
from unittest.mock import patch

from scripts import local_readiness as ready


class LocalReadinessBoundaryTests(unittest.TestCase):
    def rows(self, env, host=None, probe=False):
        args = Namespace(host=host, probe_ollama=probe, model='qwen3:1.7b',
                         whisper_model='missing-readiness-fixture.bin')
        return {row['check']: row for row in ready.inspect(args, env)}

    def test_native_loopback_plans_remain_supported(self):
        for env, host in [({}, None), ({'BOT_HOST': 'localhost'}, None),
                          ({'BOT_HOST': '::1', 'BOT_ORIGIN': 'http://[::1]:8000'}, None),
                          ({'BOT_ORIGIN': 'http://127.0.0.1:8000'}, None),
                          ({'BOT_HOST': '0.0.0.0'}, '127.0.0.1')]:
            with self.subTest(env=env, host=host):
                result = self.rows(env, host)
                self.assertEqual(result['Local account origin']['state'], 'ok')
                self.assertEqual(result['Local chat route']['state'], 'ok')
                self.assertIn('does not verify', result['Local account origin']['note'])

    def test_hosted_and_unverified_binds_are_not_ready_even_if_origin_is_loopback(self):
        cases = [
            ({'RENDER': '1', 'BOT_HOST': '0.0.0.0'}, None),
            ({'RENDER': '0', 'BOT_ORIGIN': 'http://127.0.0.1:8000'}, '127.0.0.1'),
            ({'OXYGEN_UNIFIED_ENTRY': 'pilot', 'BOT_ORIGIN': 'http://127.0.0.1:8000'}, None),
            ({'BOT_HOST': '0.0.0.0'}, None),
            ({'BOT_HOST': '0.0.0.0', 'BOT_ORIGIN': 'http://127.0.0.1:3000'}, None),
            ({'BOT_HOST': '127.0.0.1'}, '0.0.0.0'),
            ({'BOT_ORIGIN': 'https://oxygen.example'}, None),
            ({'BOT_ORIGIN': 'http://user:dummy-secret@127.0.0.1'}, None),
        ]
        with patch.object(ready.http.client, 'HTTPConnection', side_effect=AssertionError('unexpected probe')):
            for env, host in cases:
                with self.subTest(env=env, host=host):
                    result = self.rows(env, host, probe=True)
                    self.assertEqual(result['Local account origin']['state'], 'unavailable')
                    self.assertEqual(result['Local chat route']['state'], 'unavailable')
                    self.assertEqual(result['Ollama weights']['state'], 'not probed')
                    self.assertNotIn('dummy-secret', json.dumps(result))

    def test_local_origin_does_not_imply_local_model_route(self):
        for env in ({'BOT_PROVIDER': 'openai'}, {'BOT_OLLAMA_HOST': 'remote.invalid'}):
            with self.subTest(env=env), patch.object(ready, 'ollama_tag', side_effect=AssertionError('unexpected probe')):
                result = self.rows(env, probe=True)
                self.assertEqual(result['Local account origin']['state'], 'ok')
                self.assertEqual(result['Local chat route']['state'], 'unavailable')
                self.assertEqual(result['Ollama weights']['state'], 'not probed')

    def test_native_probe_still_uses_explicit_loopback_tag_check(self):
        with patch.object(ready, 'ollama_tag', return_value=(True, 'fixture model listed')) as call:
            result = self.rows({'BOT_OLLAMA_HOST': 'localhost', 'BOT_OLLAMA_PORT': '11435'}, probe=True)
            call.assert_called_once_with('qwen3:1.7b', 'localhost', '11435')
            self.assertEqual(result['Ollama weights']['state'], 'ok')

    def test_cli_hosted_regression_is_a_failing_preflight_without_any_provider_call(self):
        env = {k: os.environ[k] for k in ('PATH', 'SYSTEMROOT', 'WINDIR') if k in os.environ}
        env.update(RENDER='1', BOT_HOST='0.0.0.0')
        completed = subprocess.run([sys.executable, str(ready.ROOT/'scripts/local_readiness.py'),
                                    '--json', '--probe-ollama'], env=env, capture_output=True,
                                   text=True, timeout=15, check=False)
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertEqual(completed.stderr, '')
        result = {row['check']: row for row in json.loads(completed.stdout)}
        self.assertEqual(result['Local account origin']['state'], 'unavailable')
        self.assertEqual(result['Local chat route']['state'], 'unavailable')
        self.assertEqual(result['Ollama weights']['state'], 'not probed')
        self.assertIn('Hosted/Render', result['Local account origin']['note'])


if __name__ == '__main__':
    unittest.main()
