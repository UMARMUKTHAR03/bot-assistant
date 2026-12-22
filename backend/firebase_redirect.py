"""Opt-in Firebase Google sign-in helper relay on the app origin.

Only the configured project's official helper resources, never an arbitrary URL.
Browser requests are not forwarded wholesale (in particular no Oxygen cookies).
"""
from http.client import HTTPException, HTTPSConnection
import re
from threading import BoundedSemaphore
from urllib.parse import urlsplit

HELPERS = frozenset("/__/auth/"+x for x in
    ("handler", "handler.js", "experiments.js", "iframe", "iframe.js", "links", "links.js"))
MAX_RESPONSE = 1024 * 1024


class FirebaseRedirectHelpers:
    def __init__(self, project):
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
            raise ValueError("Expected a Firebase project ID.")
        self.upstream = project+".firebaseapp.com"
        self.slots = BoundedSemaphore(8)

    def handle(self, h, expected_host):
        path = h.path.partition("?")[0]
        def done(status, body=b"", content_type="text/plain; charset=utf-8", destination=None, policies=()):
            # Do not reuse a connection with an unconsumed or rejected request body.
            h.close_connection = True
            h.send_response(status)
            h.send_header("Content-Length", str(len(body)))
            h.send_header("Content-Type", content_type)
            h.send_header("Cache-Control", "no-store")
            h.send_header("Referrer-Policy", "no-referrer")
            h.send_header("X-Content-Type-Options", "nosniff")
            h.send_header("Content-Security-Policy", "frame-ancestors 'self'")
            for policy in policies:
                h.send_header("Content-Security-Policy",policy)
            if destination:
                h.send_header("Location",destination)
            h.end_headers()
            if h.command!="HEAD" and body:
                h.wfile.write(body)
            return True
        if (path not in HELPERS or h.headers.get_all("Host") != [expected_host]
                or len(h.path)>8192 or not h.path.isascii()
                or any(ord(c)<33 or ord(c)==127 for c in h.path)):
            return done(404)
        if h.command not in ("GET","HEAD","POST") or (h.command=="POST" and path!="/__/auth/handler"):
            return done(405)
        if h.headers.get_all("Transfer-Encoding"):
            return done(400)
        headers={"Accept-Encoding":"identity"}  # No Cookie, Origin, Authorization, Referer or forwarding headers.
        body=None
        if h.command=="POST":
            lengths=h.headers.get_all("Content-Length") or []
            if (len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,5}",lengths[0]) or int(lengths[0])>16384
                    or h.headers.get_content_type()!="application/x-www-form-urlencoded"):
                return done(400)
            body=h.rfile.read(int(lengths[0]))
            if len(body)!=int(lengths[0]):
                return done(400)
            headers["Content-Type"]="application/x-www-form-urlencoded"
        if not self.slots.acquire(blocking=False):
            return done(503)
        conn=None
        try:
            # HTTPSConnection's standard TLS verification is mandatory; no automatic redirects.
            conn=HTTPSConnection(self.upstream,timeout=6)
            conn.request(h.command,h.path,body=body,headers=headers)
            res=conn.getresponse()
            if res.status in (301,302,303,307,308):
                # The helper can send the browser to Google or back to the exact login
                # page. The relay itself never follows these locations.
                dest=res.getheader("Location") or ""
                u=urlsplit(dest)
                own=tuple("/auth/firebase/login"+suffix for suffix in ("","#signup","#qr-phone","#qr-phone-signup"))
                allowed=(u.scheme=="https" and u.netloc=="accounts.google.com") or dest in own or dest in tuple("https://"+expected_host+x for x in own)
                if (path!="/__/auth/handler" or not allowed
                        or len(dest)>8192 or not dest.isascii() or any(ord(c)<33 or ord(c)==127 for c in dest)):
                    return done(502)
                return done(res.status,destination=dest)
            if res.status!=200:
                return done(502)
            typ=(res.getheader("Content-Type") or "").partition(";")[0].lower().strip()
            allowed=("text/javascript","application/javascript","application/x-javascript") if path.endswith(".js") else ("text/html",)
            if typ not in allowed:
                return done(502)
            if (res.getheader("Content-Encoding") or "identity").lower()!="identity":
                return done(502)
            # Keep Firebase's content restrictions alongside our frame restriction,
            # without directing browser policy reports (with callback URLs) elsewhere.
            policies=[]
            for k,v in res.getheaders():
                if k.lower()=="content-security-policy":
                    if len(v)>8192 or not v.isascii() or any(ord(c)<32 or ord(c)==127 for c in v):
                        return done(502)
                    policy="; ".join(d.strip() for d in v.split(";") if d.strip() and
                        d.split()[0].lower() not in ("report-to","report-uri"))
                    if policy:policies.append(policy)
            payload=res.read(MAX_RESPONSE+1)
            if len(payload)>MAX_RESPONSE:
                return done(502)
            return done(200,payload,typ+"; charset=utf-8",policies=policies)
        except (HTTPException,OSError,ValueError):
            return done(502)
        finally:
            if conn is not None:
                conn.close()
            self.slots.release()
