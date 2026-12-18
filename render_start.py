"""Run one private CPU inference slot alongside the account server."""
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

if __name__ == "__main__":
    root = Path(os.environ.get("BOT_MODEL_DIR", ".")).resolve()
    folder = root / "build" / "bin"
    if os.getenv("RENDER_EXTERNAL_URL"):
        os.environ["BOT_ORIGIN"] = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")
    command = [sys.executable, "app.py", "--accounts", "--host", "0.0.0.0",
               "--whisper-model", "models/ggml-tiny-q5_1.bin"]
    if os.getenv("BOT_PROVIDER", "embedded") != "embedded":
        os.execv(sys.executable, command)
    proc = subprocess.Popen([
        str(folder / "llama-server"), "-m", str(root / "model.gguf"), "-a", "SmolLM2-135M",
        "--host", "127.0.0.1", "--port", "9123", "-t", "1", "-c", "2048",
        "-np", "1", "-b", "128", "-ub", "64", "--no-webui",
    ], env={"LD_LIBRARY_PATH":str(folder),"PATH":os.environ["PATH"],"OMP_NUM_THREADS":"1"})
    try:
        for _ in range(120):
            if proc.poll() is not None:
                raise SystemExit("Inference process stopped")
            try:
                with urllib.request.urlopen("http://127.0.0.1:9123/health",timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(1)
        else:
            raise SystemExit("Inference startup timed out")
        server = subprocess.Popen(command)
        while proc.poll() is None and server.poll() is None:
            time.sleep(2)
        server.terminate()
        raise SystemExit(1)
    finally:
        proc.terminate()
