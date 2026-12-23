"""Inspect the local visitor runtime without downloading models, sending prompts, or reading keys."""
import argparse
import http.client
import json
import os
import shutil
import sys
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import local_images

LOOPBACK_HOSTS = ('127.0.0.1', '::1', 'localhost')


def ollama_tag(model, host, port):
    if host not in LOOPBACK_HOSTS:
        return False, 'Not probed: this command only inspects a loopback Ollama server.'
    conn = None
    try:
        conn = http.client.HTTPConnection(host, int(port), timeout=2)
        conn.request('GET', '/api/tags')
        response = conn.getresponse()
        if response.status != 200:
            return False, 'Ollama model list unavailable.'
        raw = response.read(262145)
        if len(raw) > 262144:
            return False, 'Ollama model list exceeds the inspection limit.'
        rows = json.loads(raw)['models']
        if isinstance(rows, list) and any(isinstance(row, dict) and row.get('name') == model for row in rows):
            return True, 'Local model listed; no prompt submitted.'
        return False, 'Requested local model is not installed.'
    except (OSError, ValueError, TypeError, KeyError, OverflowError, http.client.HTTPException):
        return False, 'Could not read the local Ollama model list.'
    finally:
        if conn is not None:
            conn.close()


def inspect(args, env):
    rows = []
    def add(name, state, note):
        rows.append({'check':name,'state':state,'note':note})
    origin = env.get('BOT_ORIGIN', '')
    bind_host = getattr(args, 'host', None) or env.get('BOT_HOST') or '127.0.0.1'
    # Match the trusted process configuration used by app.local_personal_keys_allowed.
    # This is a native preflight: even a loopback origin does not establish that
    # a wildcard/container bind is published exclusively to loopback.
    hosted = bool(env.get('RENDER') or env.get('OXYGEN_UNIFIED_ENTRY'))
    private = (not hosted and bind_host in LOOPBACK_HOSTS
               and local_images.visitor_workspace(bind_host, origin))
    if hosted:
        origin_note = 'Hosted/Render guest configuration detected; personal keys are not supported here.'
    elif bind_host not in LOOPBACK_HOSTS:
        origin_note = ('Non-loopback bind: private exposure cannot be verified by this native preflight. '
                       'For Compose verify loopback-only port publication separately.')
    elif not private:
        origin_note = 'Use a valid loopback BOT_ORIGIN matching the native app address and port.'
    else:
        origin_note = ('Native loopback configuration only; match BOT_ORIGIN to the actual app address and port. '
                       'This does not verify a running server or personal API keys.')
    add('Local account origin', 'ok' if private else 'unavailable', origin_note)
    cloud = (env.get('BOT_PROVIDER', 'ollama') != 'ollama'
             or env.get('BOT_OLLAMA_HOST', '127.0.0.1') not in LOOPBACK_HOSTS)
    local_chat = private and not cloud
    add('Local chat route', 'ok' if local_chat else 'unavailable',
        'Expected the native loopback Ollama workspace, not hosted guest, cloud inference or unverified network exposure.')
    if args.probe_ollama and local_chat:
        okay, msg = ollama_tag(args.model, env.get('BOT_OLLAMA_HOST','127.0.0.1'), env.get('BOT_OLLAMA_PORT','11434'))
        add('Ollama weights', 'ok' if okay else 'unavailable', msg)
    else:
        add('Ollama weights', 'not probed', ('Not probed: native local chat configuration was not established.'
                                             if args.probe_ollama else 'Use --probe-ollama for a loopback model-list check.'))
    path = Path(args.whisper_model)
    installed = find_spec('pywhispercpp') is not None or bool(shutil.which('whisper-cli')) or (ROOT/'whisper'/'whisper-cli.exe').is_file()
    valid = env.get('TRANSCRIPTION_PROVIDER') != 'openai' and installed and path.is_file() and path.stat().st_size > 0
    add('Local dictation', 'configured' if valid else 'unavailable', 'Needs a local Whisper backend and multilingual weights. No microphone is accessed.')
    state, note = local_images.status(env)
    add('Local diffusion', state, note)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe-ollama', action='store_true', help='GET the loopback model list without inference')
    parser.add_argument('--model', default='qwen3:1.7b')
    parser.add_argument('--host', help='Match the intended native app.py --host override (otherwise BOT_HOST or 127.0.0.1)')
    parser.add_argument('--whisper-model', default=str(ROOT/'models'/'ggml-base.bin'))
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    rows = inspect(args, os.environ)
    print(json.dumps(rows, indent=2) if args.json else '\n'.join(f"{r['check']}: {r['state']}. {r['note']}" for r in rows))
    return int(any(r['state'] == 'unavailable' for r in rows))


if __name__ == '__main__':
    raise SystemExit(main())
