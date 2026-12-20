"""Read-only staging view of the pre-existing Oxygen shell. Native server/data are never loaded."""
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from types import MappingProxyType
from hosted_auth import ProviderUnavailable

WORKSPACE="/oxygen-account/workspace/"
ROOT=Path(__file__).resolve().parent
NATIVE=ROOT/"native-shell"
BASE_ASSETS={
    **{"/"+name+".css":"css/"+name+".css" for name in (
        "styles","profile","voice","space","browser","shell","mobile","platform","skydive")},
    **{"/icon-"+size+".png":"icons/icon-"+size+".png" for size in ("180","192","512")},
    "/favicon.ico":"dot.svg",
}
ABSOLUTE=MappingProxyType(BASE_ASSETS|{"/account.js":"workspace-bridge.js"})
JS_PATTERN=re.compile(rb'\n    <script src="/[a-z][a-z-]*\.js" defer></script>')
NATIVE_REVISION="65c1119127e6ffd5fb6df7837220f9b0ea87f6e2"
SOURCE_SHA="45b424c25d40cae08d585e998c6220282129800a5de97bcd539f162780a78aa1"
FOOTER=b'<div class="user-meta">\n                        <strong>Oxygen</strong>'
MARKER=b'<div class="app-shell">'
NOTICE=(b'<aside id="staged-workspace-notice" style="padding:.6rem 1rem" role="note">'
        b'<strong>Workspace preview.</strong> Only account access is enabled here. '
        b'<a href="/oxygen-app/">Open guest Chat and Mic</a> &middot; '
        b'<a href="/oxygen-account/logout">Log out</a></aside>')


def workspace_route(path):
    """Never accept user-selected paths, traversal, query-selected account IDs or legacy APIs."""
    plain=path.split("?",1)[0]
    return plain.startswith(WORKSPACE) or plain in ABSOLUTE


def checked_asset(base,rel,sums):
    path=(base/rel).resolve()
    if not path.is_relative_to(base.resolve()):
        raise ValueError("Staged static asset escaped its folder.")
    b=path.read_bytes()
    if sha256(b).hexdigest()!=sums[rel]:
        raise ValueError("Staged asset fingerprint mismatch.")
    return b


class NativeWorkspaceAdapter:
    """Immutable allowlisted assets; no account lookup other than the request's verified UID profile."""
    def __init__(self,base=NATIVE):
        base=Path(base).resolve()
        source=json.loads((base/"PROVENANCE.json").read_text())
        if source.get("native_revision")!=NATIVE_REVISION or source.get("source_shell_sha256")!=SOURCE_SHA:
            raise ValueError("Unsupported native workspace snapshot.")
        sums=source["files"]
        baseline=checked_asset(base,"index.html",sums)
        if (sha256(baseline).hexdigest()!=source.get("rendered_template_sha256")
                or baseline.count(FOOTER)!=1 or baseline.count(MARKER)!=1
                or len(JS_PATTERN.findall(baseline))!=15):
            raise ValueError("Native workspace template changed.")
        self.template=baseline
        assets={}
        for route,rel in BASE_ASSETS.items():
            mime=("text/css; charset=utf-8" if rel.endswith(".css")
                  else "image/png" if rel.endswith(".png") else "image/svg+xml")
            assets[route]=(mime,checked_asset(base,rel,sums))
        self.assets=MappingProxyType(assets)
        self.bridge=(ROOT/"workspace-bridge.js").read_bytes()

    def lookup(self,path,uid,name):
        if (not isinstance(uid,str) or not 1<=len(uid)<=128 or
            not isinstance(name,str) or not 1<=len(name)<=80):
            raise ProviderUnavailable
        if path==WORKSPACE:
            # Do not boot legacy native adapters: they consult native settings/history/browser storage.
            # Retain existing workspace markup/styles and bind only authenticated display text.
            body=JS_PATTERN.sub(b"",self.template)
            body=body.replace(b'<link rel="manifest" href="/manifest.webmanifest">',b"",1)
            body=body.replace(b"</head>",b'<script src="/account.js" defer></script>\n</head>',1)
            actual=b'<div class="user-meta">\n                        <strong>'+escape(name).encode("utf8")+b"</strong>"
            body=body.replace(FOOTER,actual,1).replace(MARKER,NOTICE+MARKER,1)
            return "text/html; charset=utf-8",body
        if path=="/account.js":
            return "text/javascript; charset=utf-8",self.bridge
        # Both absolute links in native HTML and explicit protected candidate aliases.
        if path.startswith(WORKSPACE+"assets/"):
            path="/"+path.removeprefix(WORKSPACE+"assets/")
        return self.assets.get(path)
