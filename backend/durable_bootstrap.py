"""Explicit first owner setup for an EMPTY reviewed durable registry. No auto-link."""
from contextlib import closing
import re,secrets,time,unicodedata
from backend import storage
from backend.firebase_native import NativeFirebaseExchange,FirebaseExchangeDenied

def bootstrap_owner(*,db,project,uid,email,name,get_user,confirmed=False):
    if confirmed is not True or not storage.remote_enabled():
        raise FirebaseExchangeDenied()
    if (not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]",project)
        or not isinstance(uid,str) or not 1<=len(uid)<=128
        or not isinstance(email,str) or not email.isascii() or len(email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email)
        or not isinstance(name,str) or not 1<=len(name.strip())<=80 or any(c in "<>" or unicodedata.category(c).startswith("C") for c in name)):
        raise FirebaseExchangeDenied()
    user=get_user(uid)
    providers=getattr(user,"provider_data",[])
    if (user.uid!=uid or user.email!=email or user.email_verified is not True or user.disabled
        or getattr(user,"tenant_id",None) is not None or len(providers)!=1 or providers[0].provider_id!="password"):
        raise FirebaseExchangeDenied()
    NativeFirebaseExchange.initialize(db)
    with closing(storage.connect(db)) as cn,cn:
        cn.execute("BEGIN IMMEDIATE")
        row=cn.execute("""SELECT a.id,a.email FROM oxygen_firebase_native_identity i JOIN accounts a ON a.id=i.owner
           WHERE i.project=? AND i.uid=?""",(project,uid)).fetchone()
        if row and row[1]==email.casefold():
            return row[0] # Idempotent exact prior explicit pairing only.
        if cn.execute("SELECT count(*) FROM accounts").fetchone()[0] or row:
            raise FirebaseExchangeDenied()
        owner=secrets.token_hex(16)
        cn.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",(owner,email.casefold(),name.strip(),b"",secrets.token_bytes(64),int(time.time())))
        storage.reserve_workspace(cn,owner)
        cn.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",(project,uid,owner))
        return owner
