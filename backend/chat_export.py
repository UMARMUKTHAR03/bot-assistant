"""Scoped, read-only export of active text messages in the current owner's ordinary chats."""
from contextlib import closing
from datetime import date, datetime, timezone
from backend import storage

MAX_CHATS, MAX_MESSAGES, MAX_TEXT_BYTES = 250, 5000, 2 * 1024 * 1024


def _day(value):
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("Use dates in YYYY-MM-DD format.")
    try:
        normalized = date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError("Use dates in YYYY-MM-DD format.") from exc
    if normalized != value:
        raise ValueError("Use dates in YYYY-MM-DD format.")
    return normalized


def text_snapshot(state, selection):
    if selection.get("confirmed") is not True or type(selection.get("includeArchived")) is not bool:
        raise ValueError("Review your selection and confirm the private export.")
    scope, thread = selection.get("scope"), selection.get("threadId")
    if scope not in ("one", "all") or (scope == "one" and (not isinstance(thread, str) or not 1 <= len(thread) <= 64)) or (scope == "all" and thread is not None):
        raise ValueError("Choose one saved chat or all eligible chats.")
    start, end = _day(selection.get("fromDate")), _day(selection.get("toDate"))
    if start and end and start > end:
        raise ValueError("The start date must not be after the end date.")
    clauses = ["c.mode='chat'", "c.id NOT IN ('dot','__draft__','__temp__')", "c.locked=0",
               "m.voice_session IS NULL", "m.role IN ('user','assistant')", "m.content<>''"]
    values = []
    if not selection["includeArchived"]: clauses.append("c.archived=0")
    if scope == "one":
        clauses.append("c.id=?"); values.append(thread)
    for bound, comparison in ((start, ">="), (end, "<=")):
        if bound:
            clauses.append("substr(m.created_at,1,10)" + comparison + "?"); values.append(bound)
    source = " FROM conversations c JOIN messages m ON m.thread_id=c.id WHERE " + " AND ".join(clauses)
    with state.lock, closing(storage.connect(state.database)) as db, db:
        # One read snapshot; a size/count check cannot race rows being locked or edited.
        db.execute("BEGIN")
        chats, messages, size = db.execute("SELECT count(distinct c.id),count(*),coalesce(sum(length(CAST(m.content AS BLOB))),0)" + source, tuple(values)).fetchone()
        if not messages:
            raise ValueError("No eligible saved messages in that selection. Check the chat and dates.")
        if chats > MAX_CHATS or messages > MAX_MESSAGES or size > MAX_TEXT_BYTES:
            raise ValueError("That selection is too large. Choose one chat or a shorter date range. No partial file was made.")
        results = {}
        for tid, title, role, text in db.execute("SELECT c.id,c.title,m.role,m.content" + source + " ORDER BY c.updated_at DESC,c.id,m.id", tuple(values)):
            if tid not in results:
                results[tid] = {"title":title, "messages":[]}
            results[tid]["messages"].append({"role":role, "text":text})
    # Omit IDs, email, names, raw uploads, call entries, versions, keys and URLs from metadata.
    return {"format":"oxygen.chat-text.v1","createdAt":datetime.now(timezone.utc).isoformat(),
            "conversations":list(results.values()), "messageCount":messages}
