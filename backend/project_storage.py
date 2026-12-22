"""Authoritative durable project repository snapshots, never async/local DB backups.

Each revision is a bounded archive of working source files and required Git state.
The remote owner DB commits all chunks and the revision atomically before reporting
success. Local checkout exists only while an individual project operation runs.
"""
from contextlib import closing
from pathlib import Path,PurePosixPath
import hashlib,io,re,stat,zipfile
from backend import storage

CHUNK=256*1024
MAX_ARCHIVE=8*1024*1024
MAX_EXPANDED=24*1024*1024
MAX_ENTRIES=2048
MAX_REPOS=20
MAX_OWNER_ARCHIVES=24*1024*1024
REPO=re.compile(r"[a-zA-Z0-9][\w-]{0,39}",re.ASCII)
ROOT_FILE=re.compile(r"[a-zA-Z0-9][\w.-]{0,80}",re.ASCII)

def allowed(path):
    if type(path) is not str or len(path)>220 or "\\" in path or path.startswith("/") or any(x in ("",".","..") for x in path.split("/")):
        return False
    parts=path.split("/")
    if len(parts)==1:return bool(ROOT_FILE.fullmatch(parts[0]))
    if parts[0]!=".git":return False
    if path in (".git/HEAD",".git/index",".git/packed-refs"):return True
    if len(parts)==4 and parts[1]=="objects":
        if re.fullmatch(r"[0-9a-f]{2}",parts[2]) and re.fullmatch(r"[0-9a-f]{38,62}",parts[3]):return True
        if parts[2]=="pack" and re.fullmatch(r"pack-[0-9a-f]{40,64}\.(pack|idx|rev)",parts[3]):return True
    return len(parts)>=4 and parts[1]=="refs" and parts[2] in ("heads","tags") and all(ROOT_FILE.fullmatch(x) for x in parts[3:])

def archive(path):
    out=io.BytesIO();total=count=0
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for file in sorted(path.rglob("*")):
            if file.is_symlink():raise ValueError("Unsafe project file.")
            if not file.is_file():continue
            name=file.relative_to(path).as_posix()
            if not allowed(name):continue
            total+=file.stat().st_size;count+=1
            if total>MAX_EXPANDED or count>MAX_ENTRIES:raise ValueError("Project storage capacity reached.")
            z.write(file,name)
    value=out.getvalue()
    if len(value)>MAX_ARCHIVE:raise ValueError("Project history exceeds durable storage limit.")
    return value

def restore(value,path):
    if not isinstance(value,bytes) or len(value)>MAX_ARCHIVE:raise ValueError("Invalid project archive.")
    try:
        with zipfile.ZipFile(io.BytesIO(value)) as z:
            names=set();total=0
            for member in z.infolist():
                name=member.filename;mode=(member.external_attr>>16)&0xffff
                total+=member.file_size
                if (not allowed(name) or name in names or member.is_dir() or stat.S_ISLNK(mode)
                    or len(names)>=MAX_ENTRIES or total>MAX_EXPANDED):
                    raise ValueError("Unsafe project archive.")
                names.add(name)
                target=path/PurePosixPath(name)
                target.parent.mkdir(parents=True,exist_ok=True)
                if target.exists() and target.is_symlink():raise ValueError("Unsafe project path.")
                # archive is only materialized into a private temporary directory.
                target.write_bytes(z.read(member))
    except (zipfile.BadZipFile,RuntimeError,OSError):raise ValueError("Invalid project archive.") from None

class ProjectStore:
    def __init__(self,db):
        self.db=db
        with closing(storage.connect(db)) as cn,cn:
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_project_versions(
                repo TEXT PRIMARY KEY, version INTEGER NOT NULL, sha TEXT NOT NULL, chunk_count INTEGER NOT NULL)""")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_project_chunks(
                repo TEXT NOT NULL REFERENCES oxygen_project_versions(repo) ON DELETE CASCADE,
                part INTEGER NOT NULL, data BLOB NOT NULL, PRIMARY KEY(repo,part))""")
    def list(self):
        with closing(storage.connect(self.db)) as cn:
            return [row[0] for row in cn.execute("SELECT repo FROM oxygen_project_versions ORDER BY repo")]
    def load(self,repo):
        if not REPO.fullmatch(repo):raise ValueError("Invalid project.")
        with closing(storage.connect(self.db)) as cn,cn:
            cn.execute("BEGIN")
            row=cn.execute("SELECT version,sha,chunk_count FROM oxygen_project_versions WHERE repo=?",(repo,)).fetchone()
            if not row:return None,None
            if not 1<=row[2]<=(MAX_ARCHIVE+CHUNK-1)//CHUNK:raise ValueError("Invalid project revision.")
            chunks=cn.execute("SELECT part,data FROM oxygen_project_chunks WHERE repo=? ORDER BY part",(repo,)).fetchall()
            if len(chunks)!=row[2] or any(i!=part or not isinstance(data,bytes) or len(data)>CHUNK for i,(part,data) in enumerate(chunks)):
                raise ValueError("Incomplete project revision.")
            raw=b"".join(data for _,data in chunks)
            if len(raw)>MAX_ARCHIVE or hashlib.sha256(raw).hexdigest()!=row[1]:raise ValueError("Corrupt project revision.")
            return row[0],raw
    def save(self,repo,expected,raw):
        if not REPO.fullmatch(repo) or not isinstance(raw,bytes) or not 1<=len(raw)<=MAX_ARCHIVE:raise ValueError("Invalid project archive.")
        chunks=[raw[i:i+CHUNK] for i in range(0,len(raw),CHUNK)]
        with closing(storage.connect(self.db)) as cn,cn:
            cn.execute("PRAGMA foreign_keys=ON");cn.execute("BEGIN IMMEDIATE")
            row=cn.execute("SELECT version FROM oxygen_project_versions WHERE repo=?",(repo,)).fetchone()
            current=row[0] if row else None
            if current!=expected:raise ValueError("Project changed in another request. Reopen before saving.")
            used=cn.execute("SELECT COALESCE(SUM(length(data)),0) FROM oxygen_project_chunks WHERE repo<>?",(repo,)).fetchone()[0]
            if used+len(raw)>MAX_OWNER_ARCHIVES:raise ValueError("Durable project storage limit reached.")
            version=(expected or 0)+1
            if row:
                cn.execute("UPDATE oxygen_project_versions SET version=?,sha=?,chunk_count=? WHERE repo=?",(version,hashlib.sha256(raw).hexdigest(),len(chunks),repo))
                cn.execute("DELETE FROM oxygen_project_chunks WHERE repo=?",(repo,))
            else:
                if cn.execute("SELECT count(*) FROM oxygen_project_versions").fetchone()[0]>=MAX_REPOS:raise ValueError("Project storage capacity reached.")
                cn.execute("INSERT INTO oxygen_project_versions VALUES(?,?,?,?)",(repo,version,hashlib.sha256(raw).hexdigest(),len(chunks)))
            for i,chunk in enumerate(chunks):cn.execute("INSERT INTO oxygen_project_chunks VALUES(?,?,?)",(repo,i,chunk))
            return version
