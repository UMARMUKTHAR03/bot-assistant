"""Owner-local navigation edges, never an authorization boundary or a sharing grant."""
from pathlib import Path
from backend import file_privacy, storage
from backend.attachments import validate_filename
from backend.files_gen import build_document

MAX_DEPTH=4  # edges from a root
MAX_CHILDREN=24
MAX_LINKS=256

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS space_page_links (
        child_id TEXT PRIMARY KEY NOT NULL, parent_id TEXT NOT NULL,
        CHECK(child_id<>parent_id)
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS space_page_parent ON space_page_links(parent_id)")


def detach(db, source, fid):
    if source=="generated":
        db.execute("DELETE FROM space_page_links WHERE child_id=? OR parent_id=?",(fid,fid))


def page(db, fid):
    if not isinstance(fid,str) or not 1<=len(fid)<=64 or file_privacy.hidden(db,"generated",fid):
        return None
    row=db.execute("""SELECT g.filename, coalesce(m.folder,'') FROM generated_files g
        JOIN space_meta m ON m.id=g.id
        JOIN chat_file_origins o ON o.file_id=g.id AND o.source='generated'
        WHERE g.id=? AND o.kind='created' AND o.thread_id IS NULL
          AND m.source_text IS NOT NULL""",(fid,)).fetchone()
    if row and Path(row[0]).suffix.lower() in {".md",".txt"}:
        return {"id":fid, "name":row[0], "folder":row[1]}


def _parents(db,fid):
    seen={fid}
    chain=[]
    while (edge:=db.execute("SELECT parent_id FROM space_page_links WHERE child_id=?",(fid,)).fetchone()):
        fid=edge[0]
        if fid in seen or len(chain)>=MAX_DEPTH:
            return chain,False
        seen.add(fid)
        ancestor=page(db,fid)
        if not ancestor:
            return chain,False
        chain.append(ancestor)
    return chain,True


def handle(chat,db,d,now):
    source,fid=d.get("source"),d.get("id")
    current=page(db,fid) if source=="generated" else None
    if not current:
        raise ValueError("Private text page unavailable.")
    chain,complete=_parents(db,fid)
    limit_reached=(db.execute("SELECT count(*) FROM space_page_links").fetchone()[0]>=MAX_LINKS or
                   db.execute("SELECT count(*) FROM space_page_links WHERE parent_id=?",(fid,)).fetchone()[0]>=MAX_CHILDREN)
    if d["action"]=="page-navigation":
        # Never disclose an inaccessible ancestor, its identity, or its cause.
        children=[p for (child,) in db.execute(
            "SELECT child_id FROM space_page_links WHERE parent_id=? ORDER BY child_id LIMIT ?",
            (fid,MAX_CHILDREN)) if (p:=page(db,child))]
        return {"ancestors":list(reversed(chain)),"children":sorted(children,key=lambda p:(p["name"].casefold(),p["id"])),
                "canCreate":complete and len(chain)<MAX_DEPTH and not limit_reached}
    if d["action"]!="page-create-child":
        raise ValueError("Unknown page operation.")
    # Only creation with a server-assigned, previously unused ID can attach a child.
    # No attach-existing, copy-permissions, reparenting, subtree delete, or sharing.
    if not complete or len(chain)>=MAX_DEPTH:
        raise ValueError("Cannot add another page at this level.")
    if limit_reached:
        raise ValueError("Page link limit reached.")
    name=validate_filename(d.get("name"))
    body=d.get("text")
    if Path(name).suffix.lower() not in {".md",".txt"} or not isinstance(body,str) or not 0<len(body)<=100000 or "\0" in body:
        raise ValueError("Use a Markdown or text page with up to 100,000 characters.")
    name,mime,raw=build_document(name,body)
    if storage.retained_file_bytes(db,"generated")+len(raw)>512*1024**2:
        raise ValueError("Storage limit reached.")
    child=chat._store_generated_files(db,[(name,mime,raw)],file_kind="created")[0]["id"]
    db.execute("INSERT INTO space_meta(id,folder,modified,source_text) VALUES(?,?,?,?)",(child,current["folder"],now,body))
    db.execute("INSERT INTO space_page_links(child_id,parent_id) VALUES(?,?)",(child,fid))
    return {"id":child}
