from pathlib import Path
import getpass
import os
import re
import subprocess
import sys
import warnings

HERE = Path(__file__).resolve().parent

def main():
    name = os.getenv("CODESPACE_NAME", "")
    domain = os.getenv("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN")
    if os.getenv("CODESPACES") != "true" or domain != "app.github.dev" or not re.fullmatch(r"[a-z0-9-]{5,80}",name):
        raise SystemExit("Run only in an authorized GitHub Codespace with private port forwarding.")
    if not (sys.stdin.isatty() and sys.stderr.isatty()):
        raise SystemExit("Open an interactive terminal for hidden credential entry.")
    if input("Verify port 8790 is Private, and the Groq project is approved for this pilot. Type PRIVATE: ") != "PRIVATE":
        return
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            key=getpass.getpass("Groq test API key (hidden; not saved): ")
            password=getpass.getpass("New Oxygen-only password, 24+ characters (hidden; not saved): ")
        except getpass.GetPassWarning:
            raise SystemExit("Hidden entry unavailable. Server was not started.") from None
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,200}",key) or not re.fullmatch(r"[\x21-\x39\x3b-\x7e]{24,256}",password):
        raise SystemExit("Credential format did not match. The server was not started.")
    origin=f"https://{name}-8790.{domain}"
    env=dict(os.environ,OXYGEN_GROQ_API_KEY=key,OXYGEN_PILOT_PASSWORD=password)
    cmd=[sys.executable,"-B",str(HERE/"hosted-pilot"/"serve_samples.py"),
         "--origin",origin,"--port","8790","--codespaces-proxy",
         "--codespaces-upstream-host","localhost:8790",
         "--codespaces-rewritten-origin","http://localhost:8790",
         "--enable-reviewed-groq-public-samples","--enable-typed-test",
         "--enable-mic-test","--enable-oxygen-ui","--enable-interim-mic"]
    try:
        subprocess.run(cmd,env=env,timeout=600,check=True)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        print("Pilot stopped.")
    except subprocess.CalledProcessError:
        raise SystemExit("Pilot server did not start.") from None

if __name__=="__main__":
    main()
