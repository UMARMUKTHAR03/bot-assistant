"""Operator-only setup after explicitly approved actual cloud transport test."""
import argparse,os
from pathlib import Path
from backend import storage
from backend.accounts import Accounts
from backend.durable_bootstrap import bootstrap_owner

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--uid",required=True)
    p.add_argument("--email",required=True)
    p.add_argument("--name",required=True)
    p.add_argument("--confirm",required=True)
    args=p.parse_args()
    if args.confirm!="CREATE FIRST DURABLE OWNER":raise RuntimeError("Explicit confirmation required.")
    root=Path(os.environ["BOT_DATA"])
    storage.configure(root)
    if not storage.remote_enabled():raise RuntimeError("Durable storage required.")
    accounts=Accounts(root,lambda path:path)
    storage.verify_startup()
    if not storage.production_ready():raise RuntimeError("Verified actual remote startup required.")
    if os.environ.get("FIREBASE_AUTH_EMULATOR_HOST"):raise RuntimeError("Emulator not accepted.")
    from firebase_admin import auth,credentials,initialize_app
    project=os.environ["OXYGEN_FIREBASE_PROJECT_ID"]
    provider=initialize_app(credentials.Certificate(os.environ["OXYGEN_FIREBASE_CREDENTIAL_FILE"]),{"projectId":project},name="durable-owner-bootstrap")
    return bootstrap_owner(db=accounts.db,project=project,uid=args.uid,email=args.email,name=args.name,
        get_user=lambda uid:auth.get_user(uid,app=provider),confirmed=True)
if __name__=="__main__":
    try:print("Durable owner ID:",main())
    except Exception:raise SystemExit("Bootstrap stopped safely; verify configuration and existing owner mapping before retry.") from None
