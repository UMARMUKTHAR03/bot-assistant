"""A one-credit basic search. No source-page fetching, automatic retry or answer generation."""
import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from time import monotonic
from urllib.parse import urlsplit

import httpx

from guest_features import GuestFeatureError, validate_search_query

ENDPOINT = "https://api.tavily.com/search"
MAX_JSON = 128 * 1024
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", re.I)


def configured_search(env):
    mode = env.get("OXYGEN_GUEST_SEARCH", "")
    if not mode:
        return None
    key = env.get("OXYGEN_TAVILY_API_KEY", "")
    if (mode != "tavily-basic" or env.get("OXYGEN_TAVILY_FREE_PLAN_REVIEWED") != "1"
            or not re.fullmatch(r"[A-Za-z0-9_-]{16,256}", key)):
        raise ValueError("Guest search requires a reviewed Free account and complete server configuration.")
    return TavilySearch(key)


def search_query(data):
    q = validate_search_query(data)
    if set(data) != {"query"} or any(unicodedata.category(c) in ("Cc","Cs") for c in q):
        raise GuestFeatureError("Send only a search query (300 characters maximum).")
    return q


def source_url(value):
    if (not isinstance(value,str) or len(value)>2048 or not value.startswith("https://")
            or "\\" in value or any(c.isspace() or unicodedata.category(c)[0]=="C" for c in value)):
        return None
    try:
        u = urlsplit(value)
        host = u.hostname or ""
        if (u.username is not None or u.password is not None or u.port not in (None,443)
                or len(host)>253 or not HOST.fullmatch(host)
                or host.endswith((".localhost",".local",".internal",".onion",".home.arpa"))):
            return None
        return value
    except ValueError:
        return None


def clean_text(value, limit):
    if not isinstance(value,str):
        return ""
    return " ".join("".join(c if unicodedata.category(c) not in ("Cc","Cs","Cf") else " " for c in value).split())[:limit]


# Only explicit requests for current reporting: "latest Python version" is
# still a general search. Don't override a historical/quoted/defined interval.
NEWS_INTENT = re.compile(
    r"\b(?:latest|recent|breaking|current)\s+(?:news|headlines)\b|"
    r"\btoday(?:['’]s)?\s+(?:news|headlines)\b|\b(?:news|headlines)\s+today\b|"
    r"சமீபத்திய செய்திகள்|இன்றைய செய்திகள்", re.I)
EXPLICIT_CONTEXT = re.compile(
    r'["“”]|\b(?:1\d{3}|20\d\d)\b|\b(?:history|historical|archives?|definition|define|'
    r'meaning|translate|translation|before|after|between|since|yesterday|last|past|previous|'
    r'ago|months?|years?|quarter|january|february|march|april|may|june|july|august|september|october|'
    r'november|december)\b|\b\d+\s*(?:days?|weeks?|hours?)\b', re.I)


def news_window(q):
    if not NEWS_INTENT.search(q) or EXPLICIT_CONTEXT.search(q):
        return None
    return "day" if re.search(r"\btoday(?:['’]s)?\b|இன்றைய", q, re.I) else "week"


def source_time(raw):
    """Tavily's estimated publish/update date, never a scraping or request date."""
    if not isinstance(raw, str) or len(raw) > 45 or not raw.isascii():
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            return date.fromisoformat(raw)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", raw):
            value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        elif re.fullmatch(r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), \d{1,2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2}:\d{2} (?:GMT|[+-]\d{4})", raw):
            value = parsedate_to_datetime(raw)
        else:
            return None
        return value.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def search_results(payload, *, window=None, now=None):
    if not isinstance(payload,dict) or not isinstance(payload.get("results"),list):
        raise ValueError
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=1 if window == "day" else 7) if window else None
    out, seen, valid_source = [], set(), False
    for item in payload["results"][:5]:
        if not isinstance(item, dict):
            continue
        url = source_url(item.get("url"))
        title = clean_text(item.get("title"),200)
        if not url or not title or url in seen:
            continue
        valid_source = True
        stamp = source_time(item.get("published_date"))
        if isinstance(stamp, datetime):
            published = stamp.date() if stamp <= now else None
            inside = not cutoff or stamp >= cutoff
        else:
            # No time-of-day => don't guess which side of a partial boundary
            # day it falls on. A date of today is not future evidence.
            published = stamp if stamp and stamp <= now.date() else None
            inside = not cutoff or (stamp and stamp > cutoff.date())
        if cutoff and (not published or not inside):
            continue  # Never backfill undated/stale hits with a second call.
        seen.add(url)
        row = {"url":url,"title":title,"snippet":clean_text(item.get("content"),500)}
        if published:
            row["sourceDate"] = published.isoformat()
        out.append(row)
    if payload["results"] and not valid_source:
        raise ValueError
    return {"sources":out, **({"newsWindow":window} if window else {})}


class TavilySearch:
    def __init__(self, key, *, transport=None):
        self._key, self._transport = key, transport

    def search(self, data):
        q = search_query(data)
        window = news_window(q)
        params = {"query":q, "search_depth":"basic", "auto_parameters":False, "max_results":5,
                  "include_answer":False, "include_raw_content":False, "include_images":False}
        if window:
            params.update(topic="news", time_range=window, filter_by_published_date=True)
        deadline = monotonic()+20
        try:
            with httpx.Client(transport=self._transport, follow_redirects=False, trust_env=False,
                              timeout=httpx.Timeout(12,connect=4)) as client:
                with client.stream("POST", ENDPOINT, headers={"Authorization":"Bearer "+self._key,
                        "Accept":"application/json","Accept-Encoding":"identity"},
                        json=params) as res:
                    if res.status_code in (429,432,433):
                        raise GuestFeatureError("Search provider limited the request.", 429,
                            reason="provider_limited" if res.status_code == 429 else "provider_quota",
                            retry_after=res.headers.get("Retry-After"))
                    if res.status_code == 434:
                        raise GuestFeatureError("Search provider is busy.", 503, reason="provider_busy",
                            retry_after=res.headers.get("Retry-After"))
                    if res.status_code in (408, 504):
                        raise GuestFeatureError("Search provider timed out.", 504, reason="provider_timeout")
                    if res.status_code != 200:
                        raise GuestFeatureError("Search unavailable.",503)
                    size = res.headers.get("Content-Length")
                    if (res.headers.get("Content-Type","").split(";")[0].strip().lower()!="application/json"
                            or res.headers.get("Content-Encoding","identity").lower()!="identity"
                            or size is not None and (not re.fullmatch("[0-9]{1,7}",size) or int(size)>MAX_JSON)):
                        raise ValueError
                    body = bytearray()
                    for chunk in res.iter_bytes():
                        if monotonic()>deadline or len(body)+len(chunk)>MAX_JSON:
                            raise ValueError
                        body.extend(chunk)
            return search_results(json.loads(body), window=window)
        except GuestFeatureError:
            raise
        except httpx.TimeoutException:
            raise GuestFeatureError("Search timed out.",504,reason="provider_timeout") from None
        except (httpx.HTTPError,OSError,ValueError,RecursionError):
            raise GuestFeatureError("Search unavailable.",502) from None
