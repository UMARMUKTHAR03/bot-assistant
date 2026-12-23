"""Owner-local typed sidebar search. No file bytes, extracted text or provider calls."""
from contextlib import closing
from backend import conversations, file_privacy, storage
import json

_LIMIT = 50
_PAGE = 64
_FILE_TABLES = {"uploaded": ("attachment_blobs", "length(data)"),
                "generated": ("generated_files", "size_bytes")}


def _term(query):
    if not isinstance(query,str) or not 1 <= len(query.strip()) <= 160:
        raise ValueError("Enter up to 160 characters.")
    return query.strip().casefold()


def _privacy(db):
    """Known origin guard plus conservative *discovery-only* legacy suppression."""
    hidden=file_privacy.hidden_files(db)
    kinds=file_privacy.file_kinds(db)
    linked={(source,fid) for source,fid in db.execute("SELECT source,file_id FROM chat_project_files")}
    bad_metadata=False
    for attachments,files in db.execute("""SELECT m.attachments,m.files FROM messages m
                                         JOIN conversations c ON c.id=m.thread_id WHERE c.locked=1"""):
        try:
            for source,field,raw in (("uploaded","blobId",attachments),("generated","id",files)):
                items=json.loads(raw or "[]")
                if not isinstance(items,list):raise ValueError("Invalid legacy metadata.")
                for item in items:
                    if isinstance(item,dict) and isinstance(item.get(field),str):
                        key=source,item[field]
                        # A legacy file reference alone cannot prove origin. Avoid
                        # new search discovery when locked; do not revoke access.
                        if kinds.get(key,"unknown")=="unknown" and key not in linked:
                            hidden.add(key)
        except (ValueError,TypeError):
            bad_metadata=True
    return hidden,kinds,linked,bad_metadata


def _visible(privacy,source,fid):
    hidden,kinds,linked,bad_metadata=privacy
    key=(source,fid)
    return key not in hidden and not (bad_metadata and kinds.get(key,"unknown")=="unknown" and key not in linked)


def _project_matches(db,term):
    results=[]
    cursor=None
    while len(results)<_LIMIT:
        after=" AND (created_at,id)<(?,?)" if cursor else ""
        params=(term,*cursor,_PAGE) if cursor else (term,_PAGE)
        rows=db.execute("""SELECT id,name,created_at FROM chat_projects WHERE
                          (instr(lower(name),?)>0 OR length(CAST(name AS BLOB))!=length(name))"""
                        +after+" ORDER BY created_at DESC,id DESC LIMIT ?",params).fetchall()
        for pid,name,created in rows:
            if term in name.casefold():
                results.append(dict(id=pid,name=name))
                if len(results)==_LIMIT:break
        if len(rows)<_PAGE:break
        cursor=(rows[-1][2],rows[-1][0])
    return results


def _file_dict(source,row):
    fid,name,mime,size,created=row
    return dict(id=fid,name=name,mime=mime,size=size,createdAt=created,source=source,
                image=(mime or "").lower().startswith("image/"))


def _file_matches(db,term,images_only,privacy):
    matches=[]
    for source,(table,size) in _FILE_TABLES.items():
        cursor=None
        count=0
        while count<_LIMIT:
            after=" AND (created_at,id)<(?,?)" if cursor else ""
            image_clause=" AND lower(mime_type) LIKE 'image/%'" if images_only else ""
            params=(term,*cursor,_PAGE) if cursor else (term,_PAGE)
            rows=db.execute(f"""SELECT id,filename,mime_type,{size},created_at FROM {table} WHERE
                            (instr(lower(filename),?)>0 OR length(CAST(filename AS BLOB))!=length(filename))"""
                            +image_clause+after+" ORDER BY created_at DESC,id DESC LIMIT ?",params).fetchall()
            for row in rows:
                fid,name,*_=row
                if term in name.casefold() and _visible(privacy,source,fid):
                    matches.append(_file_dict(source,row));count+=1
                    if count==_LIMIT:break
            if len(rows)<_PAGE:break
            cursor=(rows[-1][4],rows[-1][0])
    matches.sort(key=lambda f:(f["createdAt"],f["id"]),reverse=True)
    return matches[:_LIMIT]


def search(state,query,category):
    term=_term(query)
    if category not in ("all","chats","projects","files","images"):
        raise ValueError("Choose a search category.")
    result={"results":[],"projects":[],"files":[]}
    if category in ("all","chats"):
        result["results"]=conversations.search(state,query)
    if category in ("all","projects","files","images"):
        with state.lock,closing(storage.connect(state.database)) as db:
            if category in ("all","projects"):
                result["projects"]=_project_matches(db,term)
            if category in ("all","files","images"):
                result["files"]=_file_matches(db,term,category=="images",_privacy(db))
    return result


def resolve(state,kind,item_id,source=None):
    """Revalidate current owner, existence and lock state after the user selects."""
    if not isinstance(item_id,str) or not item_id or len(item_id)>64:
        raise ValueError("Result is no longer available.")
    with state.lock,closing(storage.connect(state.database)) as db:
        if kind=="chat":
            row=db.execute("SELECT id,title FROM conversations WHERE id=? AND locked=0",(item_id,)).fetchone()
            if row:return {"id":row[0],"title":row[1]}
        elif kind=="project":
            row=db.execute("SELECT id,name FROM chat_projects WHERE id=?",(item_id,)).fetchone()
            if row:return {"id":row[0],"name":row[1]}
        elif kind=="file" and isinstance(source,str) and source in _FILE_TABLES:
            table,size=_FILE_TABLES[source]
            if _visible(_privacy(db),source,item_id):
                row=db.execute(f"SELECT id,filename,mime_type,{size},created_at FROM {table} WHERE id=?",
                               (item_id,)).fetchone()
                if row:
                    result=_file_dict(source,row)
                    meta=None
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='space_meta'").fetchone():
                        meta=db.execute("SELECT folder,modified FROM space_meta WHERE id=?",(item_id,)).fetchone()
                    result["folder"],result["modified"]=meta or ("",result["createdAt"])
                    return result
    raise ValueError("Result is no longer available. It may have been deleted or locked.")
