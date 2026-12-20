"""Strict, opt-in transport binding for the reviewed GitHub Codespaces owner edge."""
from dataclasses import dataclass, field
import re
import secrets

DOMAIN = "app.github.dev"
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
LOOPBACK_HOSTS = ("localhost", "127.0.0.1")


@dataclass(frozen=True)
class CodespacesProxy:
    canonical_origin: str
    canonical_host: str
    upstream_host: str
    rewritten_origin: str | None
    csrf: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)

    @classmethod
    def configure(cls, address, port, origin, env, upstream_host=None, rewritten_origin=None):
        if address != "127.0.0.1" or not 1 <= port <= 65535:
            raise ValueError("Codespaces mode must listen on 127.0.0.1 on the intended app port.")
        name = env.get("CODESPACE_NAME", "")
        label = f"{name}-{port}"
        if (env.get("CODESPACES") != "true"
                or env.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN") != DOMAIN
                or not LABEL.fullmatch(name) or not LABEL.fullmatch(label)):
            raise ValueError("Codespaces owner edge could not be identified from the environment.")
        host = f"{label}.{DOMAIN}"
        canonical = "https://" + host
        if origin != canonical:
            raise ValueError("The browser origin must match this exact Codespace and bound port.")
        upstream = upstream_host if upstream_host is not None else f"localhost:{port}"
        allowed = [f"{h}:{port}" for h in LOOPBACK_HOSTS] + list(LOOPBACK_HOSTS)
        if upstream not in allowed:
            raise ValueError("Use only the exact forwarding hop's loopback Host on the bound app port.")
        if rewritten_origin is not None:
            # No inferred exception: the reviewed edge operator must supply the one exact
            # observed rewrite and it must be a loopback HTTP authority for this port.
            address = upstream.split(":")[0]
            if rewritten_origin not in (f"http://{address}:{port}", f"http://{upstream}"):
                raise ValueError("Only a verified exact loopback Origin rewrite for this hop may be configured.")
        return cls(canonical, host, upstream, rewritten_origin)

    def allows_edge(self, peer, headers):
        return (peer == "127.0.0.1"
                and headers.get_all("Host") == [self.upstream_host]
                and headers.get_all("X-Forwarded-Host") == [self.canonical_host]
                and headers.get_all("X-Forwarded-Proto") == ["https"])

    def allows_origin(self, origin):
        return origin == [self.canonical_origin] or (
            self.rewritten_origin is not None and origin == [self.rewritten_origin])
