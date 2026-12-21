"""Offline by default. Server auth routes for the owner-gated, expiring Render staging service."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie, CookieError
import hmac
import json
import os
import re
import time

HOST = "oxygen-chat-mic-private-preview.onrender.com"
ORIGIN = "https://" + HOST
BASE = "/api/staged-auth/"
COOKIE = "__Host-oxygen-stage"
MAX_AGE = 3600
TOKEN = re.compile(r"[A-Za-z0-9_.-]{1,8192}")
SECURE = "; Path=/; Secure; HttpOnly; SameSite=Lax"


class Rejected(Exception):
    """Identity not proved; generic response only."""


class ProviderUnavailable(Exception):
    """Missing configuration or transient identity-provider error."""


class FirebaseProvider:
    """Use only the official Admin SDK; no home-grown token verification."""
    def __init__(self, auth_module, app):
        self.auth = auth_module
        self.app = app

    def checked(self, operation, *args, **kwargs):
        try:
            return operation(*args, app=self.app, **kwargs)
        except self.auth.CertificateFetchError:
            raise ProviderUnavailable from None
        except (self.auth.InvalidIdTokenError, self.auth.InvalidSessionCookieError,
                self.auth.RevokedIdTokenError, self.auth.RevokedSessionCookieError,
                self.auth.UserDisabledError, self.auth.UserNotFoundError, ValueError):
            raise Rejected from None
        except Exception:
            # E.g. missing IAM permissions or connectivity. Never return SDK details.
            raise ProviderUnavailable from None

    def identity(self, token):
        return self.checked(self.auth.verify_id_token, token, check_revoked=True)

    def cookie(self, token, age):
        return self.checked(self.auth.create_session_cookie, token, expires_in=timedelta(seconds=age))

    def session(self, cookie):
        return self.checked(self.auth.verify_session_cookie, cookie, check_revoked=True)

    def revoke(self, uid):
        self.checked(self.auth.revoke_refresh_tokens, uid)


def configure(env, *, host=HOST, credential_path="/etc/secrets/oxygen-firebase-stage.json",
              app_name="oxygen-email-staging"):
    origin = "https://" + host
    pid = env.get("OXYGEN_FIREBASE_PROJECT_ID", "")
    cred = env.get("OXYGEN_FIREBASE_CREDENTIAL_FILE", "")
    if (env.get("OXYGEN_STAGING_AUTH") != "firebase-email" or
        env.get("RENDER_EXTERNAL_HOSTNAME") != host or env.get("RENDER") != "true" or
        env.get("OXYGEN_AUTH_ORIGIN") != origin or not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]",pid)
        or cred != credential_path or
        env.get("FIREBASE_AUTH_EMULATOR_HOST") or os.environ.get("FIREBASE_AUTH_EMULATOR_HOST")):
        return None
    try:
        import firebase_admin
        from firebase_admin import auth, credentials
        credential = credentials.Certificate(cred)
        if credential.project_id != pid:
            return None
        app = firebase_admin.initialize_app(credential, {"projectId":pid,"httpTimeout":5},
                                            name=app_name)
        return FirebaseProvider(auth, app)
    except Exception:
        return None


@dataclass(frozen=True)
class Response:
    status: int
    code: str
    cookie: str | None = field(default=None, repr=False)
    display_name: str | None = field(default=None, repr=False)
    def headers(self):
        pairs = [("Cache-Control", "no-store"), ("Content-Type","application/json; charset=utf-8"),
                 ("X-Content-Type-Options","nosniff")]
        return pairs + ([("Set-Cookie", self.cookie)] if self.cookie else [])
    def body(self):
        value={"status": self.code}
        if self.display_name is not None:
            value["displayName"]=self.display_name
        return json.dumps(value).encode("utf-8")


def asserted_uid(claims):
    if not isinstance(claims, dict):
        raise Rejected
    uid = claims.get("uid") or claims.get("sub")
    if (not isinstance(uid,str) or not 1 <= len(uid) <= 128 or
        claims.get("email_verified") is not True or
        not isinstance(claims.get("firebase"),dict) or claims["firebase"].get("sign_in_provider") != "password"):
        raise Rejected
    return uid


def session_cookie(headers):
    cookie = SimpleCookie()
    raw = headers.get_all("Cookie") or []
    if len(raw) != 1 or len(raw[0]) > 16384:
        raise Rejected
    try:
        cookie.load(raw[0])
    except CookieError:
        raise Rejected from None
    if COOKIE not in cookie or not TOKEN.fullmatch(cookie[COOKIE].value):
        raise Rejected
    return cookie[COOKIE].value


class StagedAuth:
    """Mount AFTER expiry/owner/edge gates. Do not mount on public app or live unauthenticated endpoints."""
    def __init__(self, provider, clock=time.time, profiles=None, *, host=HOST, pilot_email=None):
        self.provider, self.clock, self.profiles = provider, clock, profiles
        self.host, self.origin = host, "https://" + host
        self.pilot_email = pilot_email.encode("ascii") if pilot_email else None

    def permitted_uid(self, claims):
        uid=asserted_uid(claims)
        if self.pilot_email is not None:
            address=claims.get("email")
            if (not isinstance(address,str) or not address.isascii() or
                not hmac.compare_digest(address.lower().encode("ascii"),self.pilot_email)):
                raise Rejected
        return uid

    def principal(self, headers, *, owner_allowed, expires):
        """Server-only uid for workspace authorization; never identify or link accounts by email."""
        self.check_gate(headers, owner_allowed, expires)
        return self.permitted_uid(self.provider.session(session_cookie(headers)))

    def workspace_profile(self, headers, *, owner_allowed, expires):
        uid=self.principal(headers,owner_allowed=owner_allowed,expires=expires)
        if self.profiles is None:
            raise ProviderUnavailable
        name=self.profiles.get(uid)
        if name is None:
            raise Rejected
        return uid,name

    def check_gate(self, headers, allowed, expires):
        if (allowed is not True or not isinstance(expires, (int,float))
            or not self.clock() < expires <= self.clock() + 24*3600
            or headers.get_all("Host") != [self.host] or headers.get_all("X-Forwarded-Proto") != ["https"]
            or self.provider is None):
            raise ProviderUnavailable

    def route(self, method, path, headers, body, *, owner_allowed, expires):
        if path not in (BASE+"session", BASE+"logout", BASE+"profile"):
            return Response(404,"not_found")
        clear = COOKIE+"=; Max-Age=0"+SECURE
        try:
            self.check_gate(headers, owner_allowed, expires)
            if method == "GET" and path == BASE+"profile":
                uid=self.principal(headers,owner_allowed=owner_allowed,expires=expires)
                if self.profiles is None:
                    raise ProviderUnavailable
                name=self.profiles.get(uid)
                return Response(200,"needs_onboarding" if name is None else "ready",display_name=name)
            if method == "GET" and path == BASE+"session":
                self.principal(headers,owner_allowed=owner_allowed,expires=expires)
                return Response(200,"authenticated")
            if method != "POST":
                return Response(405,"method_not_allowed")
            # Exact Origin AND non-simple header. Absolutely no cross-origin CORS/OPTIONS grants.
            if (headers.get_all("Origin") != [self.origin] or
                headers.get_all("X-Oxygen-Auth") != ["1"]):
                return Response(403,"request_denied")
            if headers.get_all("Content-Type") != ["application/json"]:
                return Response(415,"json_required")
            if not isinstance(body,bytes) or len(body)>12288:
                return Response(413,"invalid_size")
            try:
                obj=json.loads(body)
            except (ValueError, UnicodeError, RecursionError):
                return Response(400,"invalid_request")
            if path == BASE+"profile":
                uid=self.principal(headers,owner_allowed=owner_allowed,expires=expires)
                if self.profiles is None:
                    raise ProviderUnavailable
                from profiles import onboarding_values
                try:
                    name=onboarding_values(obj,datetime.fromtimestamp(self.clock(),timezone.utc).date())
                except ValueError:
                    return Response(400,"check_name_and_birthday")
                return Response(200,"ready",display_name=self.profiles.first(uid,name))
            if path == BASE+"logout":
                if obj != {}:
                    return Response(400,"invalid_request")
                try:
                    uid=self.principal(headers,owner_allowed=owner_allowed,expires=expires)
                    self.provider.revoke(uid)
                except Rejected:
                    pass  # expired/invalid session is already signed out
                except ProviderUnavailable:
                    # Do not claim successful server-side revocation. Retain cookie to retry.
                    return Response(503,"logout_retry")
                return Response(200,"signed_out",clear)
            if not isinstance(obj,dict) or set(obj)!={"idToken"} or not isinstance(obj["idToken"],str) or not TOKEN.fullmatch(obj["idToken"]):
                return Response(400,"invalid_request")
            token=obj["idToken"]
            claims=self.provider.identity(token)
            self.permitted_uid(claims)
            when=claims.get("auth_time")
            if type(when) is not int or not 0 <= self.clock()-when <= 300:
                raise Rejected
            age=min(MAX_AGE,int(expires-self.clock()))
            if age < 300:  # official SDK minimum; never exceed preview TTL
                return Response(503,"preview_ending")
            session=self.provider.cookie(token,age)
            if isinstance(session,bytes):
                session=session.decode("ascii")
            if not isinstance(session,str) or not TOKEN.fullmatch(session):
                raise ProviderUnavailable
            return Response(200,"authenticated",COOKIE+"="+session+"; Max-Age="+str(age)+SECURE)
        except Rejected:
            return Response(401,"verification_required")
        except (ProviderUnavailable, UnicodeError):
            return Response(503,"auth_unavailable")
