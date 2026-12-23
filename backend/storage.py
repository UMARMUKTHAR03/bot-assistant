"""Database routing prerequisite. Direct remote libSQL only; never cache or fall back.

The remote slot registry assigns one pre-provisioned database to each exact owner,
inside the account transaction. The local desktop mode remains default.
"""
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json,os,re,sqlite3,threading
from urllib.parse import urlsplit

class StorageUnavailable(sqlite3.OperationalError): pass

OWNER=re.compile(r"[0-9a-f]{32}")
SLOT=re.compile(r"[a-z][a-z0-9-]{0,31}")
HOST=re.compile(r"[a-z0-9][a-z0-9.-]{2,200}\.turso\.io")

@dataclass(frozen=True,repr=False)
class Endpoint:
    url:str
    token:str
    @property
    def fingerprint(self):return sha256(self.url.encode()).hexdigest()

def parse_endpoint(value):
    if type(value) is not dict or set(value)!={"url","token"}:raise StorageUnavailable("Invalid storage endpoint configuration.")
    try:
        url=urlsplit(value["url"])
        token=value["token"]
        if (url.scheme not in ("libsql","https") or not HOST.fullmatch(url.hostname or "") or url.netloc!=url.hostname
            or url.path not in ("","/") or url.query or url.fragment or not isinstance(token,str)
            or not re.fullmatch(r"[!-~]{20,8192}",token)):
            raise ValueError()
        return Endpoint("libsql://"+url.hostname,token)
    except (TypeError,ValueError):
        raise StorageUnavailable("Invalid storage endpoint configuration.") from None

def parse_config(value):
    if type(value) is not dict or set(value)!={"registry","slots"} or type(value["slots"]) is not dict or not 1<=len(value["slots"])<=98:
        raise StorageUnavailable("Invalid storage slot configuration.")
    endpoints={key:parse_endpoint(item) for key,item in value["slots"].items() if isinstance(key,str) and SLOT.fullmatch(key)}
    registry=parse_endpoint(value["registry"])
    if len(endpoints)!=len(value["slots"]) or len({e.url for e in [registry,*endpoints.values()]})!=len(endpoints)+1:
        raise StorageUnavailable("Storage endpoints must be unique.")
    return registry,endpoints

def safe_call(fn,*args):
    try:return fn(*args)
    except sqlite3.Error:raise
    except Exception as exc:
        # libsql 0.1.11 exposes ValueError for SQLite constraints. Never log its raw
        # error text, which can include SQL values, network URLs or provider detail.
        message=str(exc).lower()
        if isinstance(exc,ValueError) and ("constraint failed" in message or "sqlite_constraint" in message):
            raise sqlite3.IntegrityError("Database constraint rejected.") from None
        raise StorageUnavailable("Remote storage operation failed.") from None

class Cursor:
    def __init__(self,cursor):self.raw=cursor
    def fetchone(self):return safe_call(self.raw.fetchone)
    def fetchall(self):return safe_call(self.raw.fetchall)
    @property
    def rowcount(self):return self.raw.rowcount
    @property
    def lastrowid(self):return self.raw.lastrowid
    def __iter__(self):
        # The existing callers only iterate bounded SQL results.
        return iter(self.fetchall())

class Connection:
    def __init__(self,conn):self.raw=conn
    def execute(self,sql,args=()):return Cursor(safe_call(self.raw.execute,sql,args))
    def executemany(self,sql,rows):return Cursor(safe_call(self.raw.executemany,sql,[list(row) for row in rows]))
    def executescript(self,sql):return safe_call(self.raw.executescript,sql)
    def commit(self):return safe_call(self.raw.commit)
    def rollback(self):return safe_call(self.raw.rollback)
    def close(self):return safe_call(self.raw.close)
    def __enter__(self):return self
    def __exit__(self,kind,value,tb):
        if kind is None:self.commit()
        else:self.rollback()
        return False

class Router:
    def __init__(self,root,registry,slots,driver,*,production=False):
        self.root=Path(root).resolve()
        self.registry,self.slots,self.driver=registry,dict(slots),driver
        self.lock=threading.RLock()
        self.cache={}
        self.production=production is True
        self.ready=False
    def _open(self,endpoint):
        try:
            conn=Connection(self.driver(database=endpoint.url,auth_token=endpoint.token))
            conn.execute("PRAGMA foreign_keys=ON")
            # Explicit proof of foreign key mode; no fallback to local storage.
            if conn.execute("PRAGMA foreign_keys").fetchone()[0]!=1:
                conn.close();raise StorageUnavailable("Remote foreign keys are not enabled.")
            return conn
        except sqlite3.Error:raise
        except Exception:raise StorageUnavailable("Remote storage unavailable.") from None
    def initialize(self,cn):
        cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_storage_slots(
            slot TEXT PRIMARY KEY, endpoint_digest TEXT NOT NULL UNIQUE,
            owner TEXT UNIQUE REFERENCES accounts(id))""")
        existing=dict(cn.execute("SELECT slot,endpoint_digest FROM oxygen_storage_slots"))
        if set(existing)-set(self.slots):
            raise StorageUnavailable("Configured slots may not be removed.")
        for name,endpoint in self.slots.items():
            if name in existing and existing[name]!=endpoint.fingerprint:
                raise StorageUnavailable("Storage endpoint changed; reviewed migration required.")
            cn.execute("INSERT OR IGNORE INTO oxygen_storage_slots(slot,endpoint_digest) VALUES(?,?)",(name,endpoint.fingerprint))
        if cn.execute("SELECT COUNT(*) FROM accounts a LEFT JOIN oxygen_storage_slots s ON a.id=s.owner WHERE s.owner IS NULL").fetchone()[0]:
            raise StorageUnavailable("An existing account needs explicit reviewed workspace mapping.")
    def reserve(self,cn,owner):
        if not isinstance(owner,str) or not OWNER.fullmatch(owner):raise StorageUnavailable("Invalid owner.")
        row=cn.execute("SELECT slot FROM oxygen_storage_slots WHERE owner=?",(owner,)).fetchone()
        if row:return row[0]
        row=cn.execute("SELECT slot FROM oxygen_storage_slots WHERE owner IS NULL ORDER BY slot LIMIT 1").fetchone()
        if not row:raise StorageUnavailable("Durable workspace capacity reached.")
        if cn.execute("UPDATE oxygen_storage_slots SET owner=? WHERE slot=? AND owner IS NULL",(owner,row[0])).rowcount!=1:
            raise StorageUnavailable("Could not reserve workspace.")
        return row[0]
    def _endpoint_for_owner(self,owner):
        with self.lock:
            if owner in self.cache:return self.cache[owner]
            with closing(self._open(self.registry)) as cn:
                row=cn.execute("SELECT slot,endpoint_digest FROM oxygen_storage_slots WHERE owner=?",(owner,)).fetchone()
            if not row or row[0] not in self.slots:raise StorageUnavailable("Durable workspace unavailable.")
            endpoint=self.slots[row[0]]
            if endpoint.fingerprint!=row[1]:raise StorageUnavailable("Workspace endpoint mismatch.")
            with closing(self._open(endpoint)) as cn,cn:
                cn.execute("BEGIN IMMEDIATE")
                tables={r[0] for r in cn.execute("SELECT name FROM sqlite_master WHERE type='table'") if not r[0].startswith("sqlite_")}
                if "oxygen_storage_owner" not in tables:
                    # Only a fresh empty pre-provisioned database can be assigned.
                    if tables:raise StorageUnavailable("Workspace database not empty; reviewed migration required.")
                    cn.execute("CREATE TABLE oxygen_storage_owner (id INTEGER PRIMARY KEY CHECK(id=1),owner TEXT NOT NULL,slot TEXT NOT NULL)")
                    cn.execute("INSERT INTO oxygen_storage_owner VALUES(1,?,?)",(owner,row[0]))
                elif cn.execute("SELECT owner,slot FROM oxygen_storage_owner WHERE id=1").fetchone() not in ((owner,row[0]),[owner,row[0]]):
                    raise StorageUnavailable("Workspace ownership mismatch.")
            self.cache[owner]=endpoint
            return endpoint
    def preflight(self):
        # This runs after registry schema and existing account initialization.
        with closing(self._open(self.registry)) as cn:
            rows=cn.execute("SELECT slot,endpoint_digest,owner FROM oxygen_storage_slots").fetchall()
        if {r[0] for r in rows}!=set(self.slots):raise StorageUnavailable("Durable slot registry incomplete.")
        for slot,fingerprint,owner in rows:
            endpoint=self.slots[slot]
            if endpoint.fingerprint!=fingerprint:raise StorageUnavailable("Durable slot configuration changed.")
            if owner:self._endpoint_for_owner(owner)
            else:
                with closing(self._open(endpoint)) as cn:
                    tables=[r[0] for r in cn.execute("SELECT name FROM sqlite_master WHERE type='table'") if not r[0].startswith("sqlite_")]
                    if tables:raise StorageUnavailable("Unassigned workspace must be empty.")
        self.ready=True
    def connect(self,path):
        path=Path(path).resolve()
        if path.parent!=self.root:raise StorageUnavailable("Storage path is outside the configured root.")
        if path.name=="accounts.sqlite3":return self._open(self.registry)
        if path.suffix!=".sqlite3" or not OWNER.fullmatch(path.stem):raise StorageUnavailable("Unrecognized durable database.")
        return self._open(self._endpoint_for_owner(path.stem))

# This is an isolated prerequisite; activation is intentionally not wired into production main yet.
_router=None
def install_router(router):
    global _router
    if _router is not None:raise StorageUnavailable("Storage router already initialized.")
    _router=router

def remote_enabled():return _router is not None

def connect(path,*args,**kwargs):
    if _router is None:return sqlite3.connect(path,*args,**kwargs)
    if args or kwargs:raise StorageUnavailable("Unsupported remote connection options.")
    return _router.connect(path)

def initialize_registry(cn):
    if _router is not None:_router.initialize(cn)

def reserve_workspace(cn,owner):
    if _router is not None:return _router.reserve(cn,owner)

def configure(root,env=None):
    """Explicit separate activation before Accounts; no unreviewed migration."""
    env=os.environ if env is None else env
    mode=env.get("BOT_STORAGE_MODE","local")
    if mode=="local":return
    if mode!="libsql" or env.get("OXYGEN_DURABLE_STORAGE_APPROVED")!="1":
        raise StorageUnavailable("Durable storage requires explicit reviewed configuration.")
    try:
        from cryptography.fernet import Fernet
        Fernet(env.get("BOT_CONFIG_KEY","").encode())
        from libsql import connect as driver
        path=Path(env["OXYGEN_LIBSQL_CONFIG_FILE"])
        if not path.is_absolute() or path.stat().st_size>512*1024:raise ValueError()
        def unique(pairs):
            result={}
            for k,v in pairs:
                if k in result:raise ValueError()
                result[k]=v
            return result
        registry,slots=parse_config(json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=unique))
        install_router(Router(root,registry,slots,driver,production=True))
    except StorageUnavailable:raise
    except Exception:raise StorageUnavailable("Invalid durable storage configuration.") from None

REMOTE_BLOB_MAX=1024*1024
REMOTE_BLOB_TOTAL=64*1024*1024
def retained_file_bytes(cn,source):
    table,size=("attachment_blobs","length(data)") if source=="uploaded" else ("generated_files","size_bytes")
    used=cn.execute(f"SELECT coalesce(sum({size}),0) FROM {table}").fetchone()[0]
    if cn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='space_trash'").fetchone():
        used+=cn.execute("SELECT coalesce(sum(size_bytes),0) FROM space_trash WHERE source=?",(source,)).fetchone()[0]
    if source=="generated" and cn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='space_draft_versions'").fetchone():
        used+=cn.execute("SELECT coalesce(sum(length(data)+length(CAST(source_text AS BLOB))),0) FROM space_draft_versions").fetchone()[0]
    if source=="generated" and cn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='space_draft_notes'").fetchone():
        used+=cn.execute("SELECT coalesce(sum(length(CAST(excerpt AS BLOB))+length(CAST(note AS BLOB))),0) FROM space_draft_notes").fetchone()[0]
    return used


def check_blob(cn,size):
    if not remote_enabled():return
    if size>REMOTE_BLOB_MAX:raise ValueError("Durable file limit is 1 MiB per file.")
    used=retained_file_bytes(cn,"uploaded")+retained_file_bytes(cn,"generated")
    if used+size>REMOTE_BLOB_TOTAL:raise ValueError("Durable file storage limit reached. Permanently remove unneeded files from Trash.")

def verify_startup():
    if _router is not None:_router.preflight()

def production_ready():
    # Local synthetic fixtures cannot satisfy a production activation gate.
    return bool(_router is not None and _router.production and _router.ready)


def capacity():return len(_router.slots) if _router is not None else None
