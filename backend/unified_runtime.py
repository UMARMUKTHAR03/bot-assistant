"""Production-default-off activation of the local Oxygen single-host candidate."""
from base64 import urlsafe_b64encode
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
from backend import storage
import sys

from backend.firebase_native import (FirebaseExchangeDenied, FirebaseExchangeUnavailable,
                                     NativeFirebaseExchange)
from backend.guest_static import GuestStatic
from backend.unified_entry import UnifiedEntry, auth_art_pages


def confirm_fresh_registry(db_path, project):
    """Atomically stamp an empty reviewed registry and reject mixed/foreign identities."""
    with closing(storage.connect(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS oxygen_fresh_identity_mode (
            id INTEGER PRIMARY KEY CHECK(id=1), project TEXT NOT NULL)""")
        marker=db.execute("SELECT project FROM oxygen_fresh_identity_mode WHERE id=1").fetchone()
        if marker is None:
            if db.execute("SELECT count(*) FROM accounts").fetchone()[0] or db.execute("SELECT count(*) FROM sessions").fetchone()[0] or db.execute("SELECT count(*) FROM oxygen_firebase_native_identity").fetchone()[0]:
                raise RuntimeError("Fresh signup mode requires an empty reviewed registry.")
            db.execute("INSERT INTO oxygen_fresh_identity_mode VALUES(1,?)",(project,))
        elif marker[0]!=project:
            raise RuntimeError("Fresh registry project changed; reviewed migration required.")
        if db.execute("""SELECT count(*) FROM accounts a LEFT JOIN oxygen_firebase_native_identity i
                         ON i.owner=a.id AND i.project=? WHERE i.owner IS NULL OR length(a.salt)!=0""",(project,)).fetchone()[0]:
            raise RuntimeError("Mixed or unmapped identities are not allowed in a fresh registry.")
        if db.execute("SELECT count(*) FROM oxygen_firebase_native_identity WHERE project!=?",(project,)).fetchone()[0]:
            raise RuntimeError("Foreign-project identity in fresh registry.")

def email_action_return_enabled(env, origin):
    """Set to the exact configured origin only after reviewing Firebase Authorized Domains."""
    reviewed = env.get("OXYGEN_EMAIL_ACTION_REVIEWED_ORIGIN", "")
    if not reviewed:
        return False
    if reviewed != origin:
        raise RuntimeError("Email action return origin does not match the configured Oxygen origin.")
    return True


def configured_entry(root, accounts, env=None):
    env = os.environ if env is None else env
    if env.get("OXYGEN_UNIFIED_ENTRY") != "pilot":
        return None
    if env.get("FIREBASE_AUTH_EMULATOR_HOST") or os.environ.get("FIREBASE_AUTH_EMULATOR_HOST"):
        raise RuntimeError("Firebase emulator tokens are not accepted by the unified runtime.")
    disposable = env.get("OXYGEN_UNIFIED_ALLOW_DISPOSABLE") == "1"
    durable=storage.production_ready()
    if storage.remote_enabled() and (not durable or disposable):
        raise RuntimeError("Remote storage requires verified startup and cannot use disposable account mode.")
    ephemeral=env.get("BOT_EPHEMERAL")=="1" and not durable
    if accounts is None or not accounts.origin:
        raise RuntimeError("Unified pilot requires native accounts and an exact origin.")
    if ephemeral and not disposable:
        raise RuntimeError("Use preserved storage or explicitly enable disposable test mode.")

    root = Path(root)
    origin = accounts.origin
    email_action_return = email_action_return_enabled(env, origin)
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
    mode=env.get("OXYGEN_UNIFIED_IDENTITY_MODE","paired")
    if mode not in ("paired","fresh"):raise RuntimeError("Unknown identity mode.")
    fresh=mode=="fresh"
    if fresh and (not durable or disposable or owner or firebase_uid or email
                  or env.get("OXYGEN_FRESH_REGISTRY_REVIEWED")!="1"
                  or env.get("OXYGEN_UNIFIED_SIGNUP")!="verified-password"
                  or env.get("OXYGEN_UNIFIED_USE_STAGING_PROFILE")=="1"):
        raise RuntimeError("Fresh signups require reviewed durable registry without old pairing.")
    NativeFirebaseExchange.initialize(accounts.db)
    if fresh:confirm_fresh_registry(accounts.db,project)
    with closing(storage.connect(accounts.db)) as db:
        mapped = db.execute(
            "SELECT a.id,a.email FROM oxygen_firebase_native_identity i JOIN accounts a ON i.owner=a.id"
            " WHERE i.project=? AND i.uid=?", (project, firebase_uid),
        ).fetchone()
        if not fresh and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='oxygen_fresh_identity_mode'").fetchone():
            if db.execute("SELECT 1 FROM oxygen_fresh_identity_mode").fetchone():raise RuntimeError("Fresh registry cannot switch to paired mode.")
    allow_new = disposable and not owner
    if not fresh and not allow_new and (not mapped or mapped[0] != owner or not isinstance(mapped[1],str) or mapped[1].casefold() != email.casefold()):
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

    bridge = None if fresh else NativeFirebaseExchange(db=accounts.db, project=project, verifier=verify,
                                   email=email, firebase_uid=firebase_uid, owner=owner or None,
                                   allow_new=allow_new, limit=accounts.limit,
                                   profile_name=verified_display_name if allow_new else None)
    signup = None
    if env.get("OXYGEN_UNIFIED_SIGNUP") == "verified-password":
        if allow_new or disposable or ephemeral or env.get("OXYGEN_SIGNUP_DURABLE_STORAGE_REVIEWED")!="1":
            raise RuntimeError("Signup requires reviewed persistent account configuration.")
        from backend.signup_provisioning import SignupProvisioning
        phone_enabled=env.get("OXYGEN_UNIFIED_PHONE")=="1"
        if phone_enabled and durable:
            raise RuntimeError("Phone-only schema migration requires a separate verified remote migration.")
        if phone_enabled and (env.get("OXYGEN_PHONE_STORAGE_REVIEWED")!="1" or env.get("OXYGEN_PHONE_SMS_ABUSE_REVIEWED")!="1"):
            raise RuntimeError("Phone requires explicitly reviewed storage migration and actual SMS quotas/abuse protections.")
        signup=SignupProvisioning(db=accounts.db,project=project,verifier=verify,
            get_user=lambda uid:auth.get_user(uid,app=provider),limit=accounts.limit,
            minimum_age=int(env.get("OXYGEN_SIGNUP_MINIMUM_AGE","13")),
            google_enabled=env.get("OXYGEN_UNIFIED_GOOGLE")=="1",
            apple_enabled=env.get("OXYGEN_UNIFIED_APPLE")=="1",phone_enabled=phone_enabled,qr_enabled=env.get("OXYGEN_UNIFIED_QR")=="1")
    google_helpers=None
    redirect_mode=env.get("OXYGEN_GOOGLE_SIGNIN_MODE","popup")
    if redirect_mode not in ("popup","helper-only","redirect"):
        raise RuntimeError("Unknown Google sign-in mode.")
    if redirect_mode!="popup":
        if not (signup and signup.google_enabled and env.get("OXYGEN_GOOGLE_REDIRECT_REVIEWED_ORIGIN")==origin):
            raise RuntimeError("Review the exact HTTPS origin, helper and Google callback before enabling redirect.")
        from backend.firebase_redirect import FirebaseRedirectHelpers
        google_helpers=FirebaseRedirectHelpers(project)
    mail = None
    if env.get("OXYGEN_UNIFIED_VERIFICATION_MAIL") == "brevo":
        # Requires a dedicated reviewed project callback, actual verified sender,
        # tracking disabled and persistent storage. Never enabled by the QA fixture.
        if (allow_new or disposable or ephemeral or
                env.get("OXYGEN_VERIFICATION_MAIL_HOSTING_READY")!="1" or
                env.get("OXYGEN_VERIFICATION_MAIL_TRACKING_REVIEWED")!="1" or
                env.get("OXYGEN_VERIFICATION_MAIL_PUBLIC_SENDER_REVIEWED")!="1"):
            raise RuntimeError("Verification mail requires reviewed persistent account configuration.")
        from backend.verification_mail import VerificationMail,brevo_sender
        mail=VerificationMail(db=accounts.db,project=project,public_key=api_key,owner=owner,uid=firebase_uid,
            email=email,sender=env.get("OXYGEN_VERIFICATION_MAIL_SENDER",""),verify=verify,
            get_user=lambda uid: auth.get_user(uid,app=provider),
            generate=lambda address: auth.generate_email_verification_link(address,app=provider),
            deliver=brevo_sender(env.get("OXYGEN_VERIFICATION_MAIL_BREVO_KEY","")),allow_signup=signup is not None,fresh_signup_only=fresh,reply_to=env.get("OXYGEN_VERIFICATION_MAIL_REPLY_TO", ""))
    # Only independently reviewed transport and API modules are copied into this build.
    sys.path.insert(0, str(root / "guest/public-text-backend"))
    from guest_api import GuestAPI  # Loads the guest server and its transport path.
    from groq_adapter import GroqAdapter
    from public_mic import MAX_BODY, MAX_DRAFT_BODY, MIN_BODY, transcribe
    key = env.get("OXYGEN_PUBLIC_GROQ_KEY","")
    if not re.fullmatch(r"[A-Za-z0-9_\-]{12,256}", key):
        raise RuntimeError("Set guest Chat/Mic credentials securely before enabling the pilot.")
    dist = root / "public-preview-dist"
    guest = GuestStatic(dist)
    files_enabled=env.get("OXYGEN_PUBLIC_GUEST_FILES")=="bounded"
    files_built=b'data-guest-files="bounded"' in guest.assets["index.html"][1]
    if files_enabled != files_built:
        raise RuntimeError("Guest file feature build and runtime configuration must match.")
    from guest_images import configured_images
    images = configured_images(env)
    if (images is not None) != (b'data-guest-images="cloudflare-free"' in guest.assets["index.html"][1]):
        raise RuntimeError("Guest image build and runtime configuration must match.")
    from guest_search import configured_search
    search = configured_search(env)
    if (search is not None) != (b'data-guest-search="tavily-basic"' in guest.assets["index.html"][1]):
        raise RuntimeError("Guest search build and runtime configuration must match.")
    from guest_research import modes as research_modes
    research, synthesis = research_modes(env, search is not None)
    built = guest.assets["index.html"][1]
    if (research != (b'data-guest-research="brief"' in built)
            or synthesis != (b'data-guest-synthesis="groq-snippets"' in built)):
        raise RuntimeError("Guest research build and runtime configuration must match.")
    guest_api = GuestAPI(origin, provider=GroqAdapter(key), images=images, search=search,
        research=research, synthesis=synthesis,
        mic=(MIN_BODY, MAX_BODY, MAX_DRAFT_BODY, lambda body, interim, language="auto": transcribe(body,key,draft=interim,language=language)),
        draft_enabled=True, files_enabled=files_enabled, trusted_https_proxy=env.get("RENDER")=="true",
        workspace_dictation=env.get("OXYGEN_GROQ_FREE_PLAN_REVIEWED")=="1")

    login = root / "guest/unified-auth-ui"
    page = {
        "/auth/firebase/login": ("text/html; charset=utf-8", (login / "login.html").read_bytes()),
        "/auth/firebase/login.js": ("text/javascript; charset=utf-8", (login / "login.mjs").read_bytes()),
        "/auth/firebase/bridge.mjs": ("text/javascript; charset=utf-8", (dist / "native-firebase.bundle.mjs").read_bytes()),
        "/auth/firebase/flow.mjs": ("text/javascript; charset=utf-8", (login / "native-firebase-flow.mjs").read_bytes()),
        "/auth/firebase/config": ("application/json; charset=utf-8", json.dumps({
            "enabled":True, "expectedOrigin":origin, "emailActionReturnEnabled":email_action_return, "verificationMail":mail is not None, "signupEnabled":signup is not None, "googleEnabled":signup is not None and signup.google_enabled, "appleEnabled":signup is not None and signup.apple_enabled, "phoneEnabled":signup is not None and signup.phone_enabled, "qrEnabled":signup is not None and signup.qr_enabled, "googleRedirectEnabled":redirect_mode=="redirect", "publicConfig":{
            "projectId":project, "appId":app_id, "apiKey":api_key,
            "authDomain":project+".firebaseapp.com"}
        }).encode()),
    }
    page.update(auth_art_pages(login))
    qr=None
    if signup is not None and signup.qr_enabled:
        from backend.qr_signin import QRSignIn
        qr=QRSignIn(accounts.db,project,origin)
        page["/auth/qr/approve"]=("text/html; charset=utf-8",(login/"qr-approve.html").read_bytes())
        page["/auth/qr/approve.js"]=("text/javascript; charset=utf-8",(login/"qr-approve.mjs").read_bytes())
    return UnifiedEntry(guest=guest, exchange=bridge, origin=origin, guest_api=guest_api, pages=page, verification_mail=mail, signup_exchange=signup,qr=qr,google_helpers=google_helpers)
