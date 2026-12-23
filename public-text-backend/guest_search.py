"""A one-credit basic search. No source-page fetching, automatic retry or answer generation."""
import json
import re
import unicodedata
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


def search_results(payload):
    if not isinstance(payload,dict) or not isinstance(payload.get("results"),list):
        raise ValueError
    out, seen = [], set()
    for item in payload["results"][:5]:
        if not isinstance(item, dict):
            continue
        url = source_url(item.get("url"))
        title = clean_text(item.get("title"),200)
        if not url or not title or url in seen:
            continue
        seen.add(url)
        out.append({"url":url,"title":title,"snippet":clean_text(item.get("content"),500)})
    if payload["results"] and not out:
        raise ValueError
    return {"sources":out}


class TavilySearch:
    def __init__(self, key, *, transport=None):
        self._key, self._transport = key, transport

    def search(self, data):
        q = search_query(data)
        deadline = monotonic()+20
        try:
            with httpx.Client(transport=self._transport, follow_redirects=False, trust_env=False,
                              timeout=httpx.Timeout(12,connect=4)) as client:
                with client.stream("POST", ENDPOINT, headers={"Authorization":"Bearer "+self._key,
                        "Accept":"application/json","Accept-Encoding":"identity"},
                        json={"query":q, "search_depth":"basic","auto_parameters":False,"max_results":5,
                              "include_answer":False,"include_raw_content":False,"include_images":False}) as res:
                    if res.status_code in (429,432):
                        raise GuestFeatureError("Search quota reached.",429)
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
            return search_results(json.loads(body))
        except GuestFeatureError:
            raise
        except httpx.TimeoutException:
            raise GuestFeatureError("Search timed out.",504) from None
        except (httpx.HTTPError,OSError,ValueError,RecursionError):
            raise GuestFeatureError("Search unavailable.",502) from None
