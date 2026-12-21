"""Production-default-off activation of the local Oxygen single-host candidate."""
from base64 import urlsafe_b64encode
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

from backend.firebase_native import (FirebaseExchangeDenied, FirebaseExchangeUnavailable,
                                     NativeFirebaseExchange)
from backend.guest_static import GuestStatic
from backend.unified_entry import UnifiedEntry


def configured_entry(root, accounts, env=None):
    env = os.environ if env is None else env
    if env.get("OXYGEN_UNIFIED_ENTRY") != "pilot":
        return None
    disposable = env.get("OXYGEN_UNIFIED_ALLOW_DISPOSABLE") == "1"
    if accounts is None or not accounts.origin:
        raise RuntimeError("Unified pilot requires native accounts and an exact origin.")
    if env.get("BOT_EPHEMERAL") == "1" and not disposable:
        raise RuntimeError("Use preserved storage or explicitly enable disposable test mode.")

    root = Path(root)
    origin = accounts.origin
    project = env.get("OXYGEN_FIREBASE_PROJECT_ID", "")
    api_key = env.get("OXYGEN_FIREBASE_WEB_API_KEY", "")
    app_id = env.get("OXYGEN_FIREBASE_WEB_APP_ID", "")
    owner, firebase_uid = env.get("OXYGEN_UNIFIED_NATIVE_OWNER", ""), env.get("OXYGEN_UNIFIED_FIREBASE_UID", "")
    email = env.get("OXYGEN_UNIFIED_TEST_EMAIL", "")
    auth_file = Path(env.get("OXYGEN_FIREBASE_CREDENTIAL_FILE", ""))
    if (not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project)
            or not re.fullmatch(r"AIza[A-Za-z0-9_-]{20,80}", api_key)
            or not re.fullmatch(r"1:[0-9]{4,20}:web:[0-9a-f]{10,64}", app_id)
            or not auth_file.is_absolute() or not auth_file.is_file()):
        raise RuntimeError("Unified pilot Firebase settings are incomplete.")
    NativeFirebaseExchange.initialize(accounts.db)
    with closing(sqlite3.connect(accounts.db)) as db:
        mapped = db.execute(
            "SELECT a.id,a.email FROM oxygen_firebase_native_identity i JOIN accounts a ON i.owner=a.id"
            " WHERE i.project=? AND i.uid=?", (project, firebase_uid),
        ).fetchone()
    allow_new = disposable and not owner
    if not allow_new and (not mapped or mapped[0] != owner or mapped[1].casefold() != email.casefold()):
        raise RuntimeError("Explicit existing-account pairing is required before enabling the pilot.")

    from firebase_admin import auth, credentials, initialize_app
    provider = initialize_app(credentials.Certificate(str(auth_file)),
                              {"projectId":project}, name="oxygen-native-pilot")

    def verify(token):
        try:
            return auth.verify_id_token(token, app=provider, check_revoked=True)
        except auth.CertificateFetchError:
            raise FirebaseExchangeUnavailable() from None
        except (ValueError, auth.InvalidIdTokenError, auth.RevokedIdTokenError,
                auth.UserDisabledError, auth.UserNotFoundError):
            raise FirebaseExchangeDenied() from None
        except Exception:
            raise FirebaseExchangeUnavailable() from None

    def verified_display_name(uid):
        # Staging stored the user's chosen display name elsewhere; never fetch birthdays.
        if env.get("OXYGEN_UNIFIED_USE_STAGING_PROFILE") != "1":
            return None
        try:
            from firebase_admin import firestore
            doc_id = urlsafe_b64encode(uid.encode("utf8")).decode("ascii").rstrip("=")
            doc = firestore.client(app=provider).collection("oxygen_public_auth_pilot_profiles_v1").document(doc_id)
            snap = doc.get(timeout=4)
            data = snap.to_dict() if snap.exists else None
            if data and data.get("onboardingComplete") is True:
                return data.get("displayName")
        except Exception:
            return None
        return None

    bridge = NativeFirebaseExchange(db=accounts.db, project=project, verifier=verify,
                                   email=email, firebase_uid=firebase_uid, owner=owner or None,
                                   allow_new=allow_new, limit=accounts.limit,
                                   profile_name=verified_display_name if allow_new else None)
    # Only independently reviewed transport and API modules are copied into this build.
    sys.path.insert(0, str(root / "public-text-backend"))
    from guest_api import GuestAPI  # Loads the guest server and its transport path.
    from groq_adapter import GroqAdapter
    from public_mic import MAX_BODY, MAX_DRAFT_BODY, MIN_BODY, transcribe
    key = env.get("OXYGEN_PUBLIC_GROQ_KEY","")
    if not re.fullmatch(r"[A-Za-z0-9_\-]{12,256}", key):
        raise RuntimeError("Set guest Chat/Mic credentials securely before enabling the pilot.")
    guest_api = GuestAPI(origin, provider=GroqAdapter(key),
        mic=(MIN_BODY, MAX_BODY, MAX_DRAFT_BODY, lambda body, interim: transcribe(body,key,draft=interim)),
        draft_enabled=True, trusted_https_proxy=env.get("RENDER")=="true")

    dist = root / "public-preview-dist"
    login = root / "unified-auth-ui"
    page = {
        "/auth/firebase/login": ("text/html; charset=utf-8", (login / "login.html").read_bytes()),
        "/auth/firebase/login.js": ("text/javascript; charset=utf-8", (login / "login.mjs").read_bytes()),
        "/auth/firebase/bridge.mjs": ("text/javascript; charset=utf-8", (dist / "native-firebase.bundle.mjs").read_bytes()),
        "/auth/firebase/flow.mjs": ("text/javascript; charset=utf-8", (login / "native-firebase-flow.mjs").read_bytes()),
        "/auth/firebase/config": ("application/json; charset=utf-8", json.dumps({
            "enabled":True, "expectedOrigin":origin, "publicConfig":{
            "projectId":project, "appId":app_id, "apiKey":api_key,
            "authDomain":project+".firebaseapp.com"}
        }).encode()),
    }
    return UnifiedEntry(guest=GuestStatic(dist), exchange=bridge, origin=origin, guest_api=guest_api, pages=page)
