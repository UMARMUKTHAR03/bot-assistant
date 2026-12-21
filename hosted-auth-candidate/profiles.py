"""Preview-only Firestore adapter; document keys refer to provider UID, never email."""
import base64
from datetime import date
import re
import unicodedata
from hosted_auth import ProviderUnavailable


def onboarding_values(obj, today):
    if not isinstance(obj,dict) or set(obj)!={"displayName","birthday"}:
        raise ValueError
    name,dob=obj["displayName"],obj["birthday"]
    if not isinstance(name,str) or not isinstance(dob,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",dob):
        raise ValueError
    name=name.strip()
    if not 1<=len(name)<=80 or any(unicodedata.category(c) in ("Cc","Cs") for c in name):
        raise ValueError
    if not date(1900,1,1)<=date.fromisoformat(dob)<=today:
        raise ValueError
    return name  # DOB is checked as a self-declaration only, not logged, stored or forwarded.


class StagingProfiles:
    def __init__(self, db, already_exists, collection="oxygen_preview_profiles_v1"):
        self.db,self.already_exists,self.collection=db,already_exists,collection

    def doc(self, uid):
        key=base64.urlsafe_b64encode(uid.encode("utf8")).decode("ascii").rstrip("=")
        return self.db.collection(self.collection).document(key)

    def get(self,uid):
        try:
            snap=self.doc(uid).get(timeout=5)
            if not snap.exists:
                return None
            info=snap.to_dict()
            name=info.get("displayName")
            if info.get("onboardingComplete") is not True or not isinstance(name,str) or not 1<=len(name)<=80:
                raise ValueError
            return name
        except Exception:
            raise ProviderUnavailable from None

    def first(self,uid,name):
        # Insert-only, never overwrite the existing profile on retry or re-login.
        try:
            self.doc(uid).create({"displayName":name,"onboardingComplete":True},timeout=5)
            return name
        except self.already_exists:
            previous=self.get(uid)
            if previous is None:
                raise ProviderUnavailable
            return previous
        except Exception:
            raise ProviderUnavailable from None


def configure_profiles(env, provider, *, collection="oxygen_preview_profiles_v1"):
    # Use a dedicated staging Firebase project and its default *Firestore* database.
    # Neither native workspace storage nor a production Firebase app is consulted.
    if (provider is None or env.get("OXYGEN_STAGING_PROFILES")!="firestore" or
        env.get("FIRESTORE_EMULATOR_HOST") or
        env.get("OXYGEN_FIREBASE_PROJECT_ID")!=env.get("OXYGEN_APPROVED_PROFILE_PROJECT") or
        not env.get("OXYGEN_APPROVED_PROFILE_PROJECT")):
        return None
    try:
        import os
        if os.environ.get("FIRESTORE_EMULATOR_HOST"):
            return None
        from firebase_admin import firestore
        from google.api_core.exceptions import AlreadyExists
        return StagingProfiles(firestore.client(app=provider.app), AlreadyExists, collection)
    except Exception:
        return None
