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


def ollama_tag(model, host, port):
    if host not in ('127.0.0.1', '::1', 'localhost'):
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
    add('Local account origin', 'ok' if not origin or local_images.loopback_origin(origin) else 'unavailable',
        'For native visitor mode bind the application to loopback; set BOT_ORIGIN to the same address and port.')
    cloud = (env.get('BOT_PROVIDER', 'ollama') != 'ollama' or bool(env.get('OXYGEN_UNIFIED_ENTRY'))
             or env.get('BOT_OLLAMA_HOST', '127.0.0.1') not in ('127.0.0.1', 'localhost', '::1'))
    add('Local chat route', 'unavailable' if cloud else 'ok', 'Expected the Ollama workspace, not hosted guest or cloud inference.')
    if args.probe_ollama:
        okay, msg = ollama_tag(args.model, env.get('BOT_OLLAMA_HOST','127.0.0.1'), env.get('BOT_OLLAMA_PORT','11434'))
        add('Ollama weights', 'ok' if okay else 'unavailable', msg)
    else:
        add('Ollama weights', 'not probed', 'Use --probe-ollama for a loopback model-list check.')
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
    parser.add_argument('--whisper-model', default=str(ROOT/'models'/'ggml-base.bin'))
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    rows = inspect(args, os.environ)
    print(json.dumps(rows, indent=2) if args.json else '\n'.join(f"{r['check']}: {r['state']}. {r['note']}" for r in rows))
    return int(any(r['state'] == 'unavailable' for r in rows))


if __name__ == '__main__':
    raise SystemExit(main())
