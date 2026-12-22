"""Opt-in local phone storage migration; no SMS or provider configuration."""
from contextlib import closing
import re, sqlite3
from backend import storage
from backend.firebase_native import FirebaseExchangeDenied

E164 = re.compile(r"\+[1-9][0-9]{7,14}")

def verified_phone(claims,user):
    number=claims.get("phone_number")
    identities=claims["firebase"].get("identities")
    providers=getattr(user,"provider_data",None)
    if (not isinstance(number,str) or not E164.fullmatch(number)
        or not isinstance(identities,dict) or identities.get("phone")!=[number]
        or user.phone_number!=number or user.disabled or user.uid!=claims["sub"]
        or getattr(user,"email",None) is not None or claims.get("email") is not None
        or not providers or len(providers)!=1 or providers[0].provider_id!="phone"
        or providers[0].uid!=number or providers[0].phone_number!=number):
        raise FirebaseExchangeDenied()
    return number

def initialize_phone_storage(path):
    """Explicit reviewed startup migration, never from a request. Preserve owner IDs and FKs."""
    with closing(storage.connect(path)) as db:
        db.execute("PRAGMA foreign_keys=OFF")
        with db:
            db.execute("BEGIN EXCLUSIVE")
            columns=db.execute("PRAGMA table_info(accounts)").fetchall()
            if [c[1] for c in columns]!=["id","email","name","salt","password_hash","created"]:
                raise RuntimeError("Unknown accounts schema; phone migration refused.")
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Existing foreign key inconsistency.")
            if columns[1][3]:
                if db.execute("SELECT 1 FROM sqlite_master WHERE tbl_name='accounts' AND (type='trigger' OR (type='index' AND sql IS NOT NULL))").fetchone():
                    raise RuntimeError("Custom account schema requires migration review.")
                db.execute("""CREATE TABLE oxygen_accounts_phone_migration (
                    id TEXT PRIMARY KEY, email TEXT UNIQUE, name TEXT NOT NULL,
                    salt BLOB NOT NULL, password_hash BLOB NOT NULL, created INTEGER NOT NULL)""")
                db.execute("INSERT INTO oxygen_accounts_phone_migration SELECT * FROM accounts")
                db.execute("DROP TABLE accounts")
                db.execute("ALTER TABLE oxygen_accounts_phone_migration RENAME TO accounts")
            db.execute("""CREATE TABLE IF NOT EXISTS oxygen_phone_identity (
                project TEXT NOT NULL, uid TEXT NOT NULL, number TEXT NOT NULL,
                PRIMARY KEY(project,uid), UNIQUE(project,number),
                FOREIGN KEY(project,uid) REFERENCES oxygen_firebase_native_identity(project,uid) ON DELETE CASCADE)""")
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Phone migration failed integrity check.")
        db.execute("PRAGMA foreign_keys=ON")
