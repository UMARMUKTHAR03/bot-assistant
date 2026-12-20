"""Explicit opt-in integration for RenderHandler. Not mounted in the current pilot."""
import re
from hosted_auth import BASE, Response


class StagedAuthRoutes:
    def _staged(self, method):
        if not self.path.startswith(BASE):
            return False
        if not self.allowed():  # existing Render owner password + edge + TTL before reading the body
            return True
        backend = getattr(self.server, "staged_auth", None)
        response = None
        body = b""
        if backend is None:
            response = Response(503,"auth_unavailable")
        elif method == "POST":
            lengths = self.headers.get_all("Content-Length") or []
            if (self.headers.get_all("Transfer-Encoding") or len(lengths)!=1 or
                not re.fullmatch(r"[0-9]{1,5}",lengths[0]) or int(lengths[0])>12288):
                response=Response(400,"invalid_request")
                self.close_connection=True
            else:
                body=self.rfile.read(int(lengths[0]))
                if len(body)!=int(lengths[0]):
                    response=Response(400,"invalid_request")
                    self.close_connection=True
        if response is None:
            response=backend.route(method,self.path,self.headers,body,owner_allowed=True,
                                   expires=getattr(self.server,"expires",None))
        data=response.body()
        self.send_response(response.status)
        for k,v in response.headers():
            self.send_header(k,v)
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        if method!="HEAD":
            self.wfile.write(data)
        return True

    def do_GET(self):
        if not self._staged("GET"):
            super().do_GET()

    def do_HEAD(self):
        if not self._staged("HEAD"):
            super().do_HEAD()

    def do_POST(self):
        if not self._staged("POST"):
            super().do_POST()
