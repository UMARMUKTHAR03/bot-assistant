"""Read-only news, cricket, and encyclopedia research from fixed public sources."""

import html
import json
import os
from concurrent.futures import ThreadPoolExecutor
import re
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection, HTTPException
from urllib.parse import quote, urlsplit, urlunsplit
from xml.etree import ElementTree

import httpx


FEED_HOST = "feeds.bbci.co.uk"
FEEDS = {"news": "/news/world/rss.xml", "cricket": "/sport/cricket/rss.xml"}
WIKI_HOSTS = {"en": "en.wikipedia.org", "ta": "ta.wikipedia.org"}
FEED_LIMIT = 512 * 1024
FRESH = re.compile(r"\b(?:today|latest|recent|now|current|currently|yesterday|live|this week)\b|இன்று|இன்றைய|சமீப|தற்போ|நேற்று|நேரலை")
CRICKET = re.compile(r"\b(?:cricket|ipl|t20|odi|test match)\b|கிரிக்கெட்|கிரிக்கெட|ஐபிஎல்")
NEWS = re.compile(r"\b(?:news|headlines)\b|செய்தி|தலைப்புச்")
DEEP_SEARCH = re.compile(r"\bdeep\s+research\b", re.I)
SEARCH_INTENT = re.compile(
    r"\b(?:search|look\s+up|lookup|find\s+online|web\s+search|check\s+online|search\s+online)\b|"
    r"தேடு|ஆன்லைனில்",
    re.I,
)
CURRENT_FACT = re.compile(
    r"\b(?:who is the (?:current )?(?:president|prime minister|ceo|captain|chief minister)|"
    r"release date|latest version|current (?:population|price|status|leader)|won the \d{4}|2025|2026)\b",
    re.I,
)
MATCH_RESULT = re.compile(
    r"\b(?:who won|(?:match|final) (?:scores?|results?)|(?:upcoming|next) (?:matches?|fixtures?))\b|"
    r"போட்டி முடிவு|யார் வென்ற"
)
COMMON = set(
    "the a an to of in and for on at as is are was be it that this what how who which when where "
    "can could would want tell show give please explain i me you my your do does know about with "
    "today latest recent now current currently yesterday live this week cricket ipl t20 odi score result winner won "
    "news headlines updates update fixture match world international what's tamil english answer briefly short "
    "search lookup online check find "
    "என்ன எனக்கு பற்றி சொல்லுங்கள் இன்று இன்றைய சமீபத்திய தற்போதைய கிரிக்கெட் செய்திகள் செய்தி தலைப்புச் "
    "போட்டி ஸ்கோர் முடிவு வெற்றி நேரலை நேற்று எப்படி யார் தமிழில் ஆங்கிலத்தில் பதில் தாருங்கள் பற்றி தேடு".split()
)

TAMIL_ENGLISH_TERMS = {
    "கிரிக்கெட்": "cricket",
    "இந்தியா": "india",
    "இந்திய": "india",
    "ஆஸ்திரேலியா": "australia",
    "இங்கிலாந்து": "england",
    "பாகிஸ்தான்": "pakistan",
    "இலங்கை": "sri lanka",
    "நியூசிலாந்து": "new zealand",
    "தென்னாப்பிரிக்கா": "south africa",
    "விராட்": "virat",
    "கோலி": "kohli",
    "ரோஹித்": "rohit",
    "சர்மா": "sharma",
    "தோனி": "dhoni",
    "பும்ரா": "bumrah",
    "அஸ்வின்": "ashwin",
    "உலகக்": "world",
    "கோப்பை": "cup",
    "டெஸ்ட்": "test",
    "பெண்கள்": "women",
    "சென்னை": "chennai",
    "மும்பை": "mumbai",
    "பெங்களூரு": "bengaluru",
}


def terms(text, ignored=COMMON):
    return {
        word for word in re.findall(r"[^\W_]+(?:[\u0b80-\u0bff]+[^\W_]*)*", text.casefold())
        if len(word) >= 2 and word not in ignored
    }


def topic_for(message):
    text = message.casefold()
    if DEEP_SEARCH.search(text):
        return "deep"
    if CRICKET.search(text) and (FRESH.search(text) or NEWS.search(text) or MATCH_RESULT.search(text)):
        return "cricket"
    if NEWS.search(text) and FRESH.search(text):
        return "news"
    if SEARCH_INTENT.search(text) or CURRENT_FACT.search(text):
        return "search"
    return None


def research_unavailable(message, *, enabled):
    if re.search(r"[\u0b80-\u0bff]", message):
        if not enabled:
            return "நேரடி ஆதாரங்களைச் சரிபார்க்கவில்லை. ‘Online research’ அமைப்பை இயக்கி மீண்டும் கேளுங்கள்."
        return "இந்தக் கேள்விக்குப் பொருத்தமான தேதியிட்ட ஆதாரங்களைச் சரிபார்க்க முடியவில்லை."
    if not enabled:
        return "I haven't checked live sources. Enable Online research and ask again."
    return "I couldn't verify a relevant, dated public source for this question."


USER_AGENT = "DotAssistant/1.0 (+https://github.com/UMARMUKTHAR03/bot-assistant)"


def _public_read(url):
    # Fixed public API origins only. Do not follow links returned by providers.
    try:
        with httpx.stream("GET", url, headers={"User-Agent": USER_AGENT}, timeout=6) as response:
            if response.status_code != 200:
                return b""
            body = bytearray()
            for block in response.iter_bytes():
                if len(body) + len(block) > FEED_LIMIT:
                    return b""
                body.extend(block)
            return bytes(body)
    except httpx.HTTPError:
        return b""


def fetch_feed(topic):
    # The only outbound request is a fixed provider URL. No prompt, memory, query, or cookies.
    if os.getenv("BOT_HOSTED") == "1":
        return _public_read("https://" + FEED_HOST + FEEDS[topic])
    try:
        with closing(HTTPSConnection(FEED_HOST, timeout=6)) as connection:
            connection.request("GET", FEEDS[topic], headers={"Accept": "application/rss+xml, application/xml"})
            response = connection.getresponse()
            if response.status == 200:
                body = response.read(FEED_LIMIT + 1)
                if len(body) <= FEED_LIMIT:
                    return body
    except (OSError, HTTPException):
        return _public_read("https://" + FEED_HOST + FEEDS[topic])
    return b""


def parse_feed(body, *, now=None):
    if not body or len(body) > FEED_LIMIT or b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
        return []
    now = now or datetime.now(timezone.utc)
    try:
        items = ElementTree.fromstring(body).findall("./channel/item")
    except (ElementTree.ParseError, ValueError):
        return []
    articles = []
    seen = set()
    for item in items:
        title = " ".join((item.findtext("title") or "").split())[:240]
        detail = " ".join((item.findtext("description") or "").split())[:500]
        raw_url = (item.findtext("link") or "").strip()
        try:
            url = urlsplit(raw_url)
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
            if (
                url.scheme != "https" or url.hostname not in {"www.bbc.com", "www.bbc.co.uk", "bbc.com", "bbc.co.uk"}
                or url.username or url.password or url.port is not None or not url.path.startswith(("/news/", "/sport/"))
                or published.tzinfo is None or not now - timedelta(days=21) <= published <= now + timedelta(minutes=10)
            ):
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        link = urlunsplit((url.scheme, url.netloc, url.path, "", ""))
        if not title or link in seen:
            continue
        seen.add(link)
        articles.append({
            "title": title, "url": link, "published": published.astimezone(timezone.utc).isoformat(),
            "detail": detail, "publisher": "BBC",
        })
    return sorted(articles, key=lambda article: article["published"], reverse=True)


def _sanitized_query(message):
    cleaned = SEARCH_INTENT.sub(" ", DEEP_SEARCH.sub(" ", message))
    words = [w for w in re.findall(r"[^\W_]+(?:[\u0b80-\u0bff]+[^\W_]*)*", cleaned) if len(w) >= 2]
    filtered = [w for w in words if w.casefold() not in COMMON] or words
    return " ".join(filtered)[:120]


def _wiki_json(host, path):
    if host not in WIKI_HOSTS.values():
        return None
    try:
        data = json.loads(_public_read("https://" + host + path))
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def _tamil_to_english_terms(keywords):
    translated = set()
    unresolved = []
    for word in keywords:
        if word in TAMIL_ENGLISH_TERMS:
            translated.update(terms(TAMIL_ENGLISH_TERMS[word]))
        elif re.search(r"[\u0b80-\u0bff]", word):
            unresolved.append(word)
    if unresolved:
        query = " ".join(unresolved[:3])
        search = _wiki_json(
            WIKI_HOSTS["ta"],
            "/w/api.php?action=query&list=search&format=json&utf8=1&srlimit=2&srsearch=" + quote(query),
        )
        titles = [item.get("title", "") for item in (search or {}).get("query", {}).get("search", []) if item.get("title")]
        if titles:
            lang_data = _wiki_json(
                WIKI_HOSTS["ta"],
                "/w/api.php?action=query&prop=langlinks&lllang=en&format=json&utf8=1&titles=" + quote("|".join(titles[:2])),
            )
            for page in (lang_data or {}).get("query", {}).get("pages", {}).values():
                for link in page.get("langlinks", []):
                    translated.update(terms(link.get("*", "")))
    return translated


def _fetch_wiki_extract(host, title):
    data = _wiki_json(host, "/api/rest_v1/page/summary/" + quote(title.replace(" ", "_"), safe=""))
    if not isinstance(data, dict):
        return None
    extract = " ".join((data.get("extract") or "").split())[:500]
    url = data.get("content_urls", {}).get("desktop", {}).get("page") or f"https://{host}/wiki/{quote(title.replace(' ', '_'))}"
    if not url.startswith(f"https://{host}/wiki/"):
        return None
    timestamp = data.get("timestamp")
    if not timestamp:
        return None
    return extract, url, timestamp


def search_wikipedia(message):
    query = _sanitized_query(message)
    if not query:
        return []
    langs = ["ta", "en"] if re.search(r"[\u0b80-\u0bff]", message) else ["en"]
    results = []
    seen = set()
    for lang in langs:
        host = WIKI_HOSTS[lang]
        data = _wiki_json(
            host,
            "/w/api.php?action=query&list=search&format=json&utf8=1&srlimit=3&srsearch=" + quote(query),
        )
        items = (data or {}).get("query", {}).get("search", [])
        for idx, item in enumerate(items[:2]):
            title = (item.get("title") or "").strip()[:240]
            if not title or title.casefold().endswith("(disambiguation)"):
                continue
            snippet = html.unescape(re.sub(r"<[^>]+>", "", item.get("snippet") or ""))
            detail = " ".join(snippet.split())[:500]
            published = item.get("timestamp") or datetime.now(timezone.utc).isoformat()
            url = f"https://{host}/wiki/{quote(title.replace(' ', '_'))}"
            if idx == 0:
                summary = _fetch_wiki_extract(host, title)
                if summary and summary[0]:
                    detail, url, published = summary
            if url in seen or not detail:
                continue
            seen.add(url)
            results.append({
                "title": title,
                "url": url,
                "published": published,
                "detail": detail,
                "publisher": f"Wikipedia ({lang.upper()})",
            })
        if results and lang == "ta":
            break
    return results[:3]


def search_configured_web(message, config):
    provider = (config or {}).get("search_provider", "builtin")
    api_key = ((config or {}).get("search_api_key") or "").strip()
    query = _sanitized_query(message) or " ".join((message or "").split())[:120]
    if os.getenv("BOT_HOSTED") == "1":
        provider = os.getenv("BOT_SEARCH_PROVIDER", "builtin")
        api_key = os.getenv("BOT_SEARCH_API_KEY", "")
    if not api_key or not query or provider == "builtin":
        return None
    now_iso = datetime.now(timezone.utc).isoformat()
    results = []
    try:
        if provider == "tavily":
            resp = httpx.post(
                "https://api.tavily.com/search",
                json={"api_key": api_key, "query": query, "max_results": 4, "search_depth": "basic"},
                timeout=10.0,
            )
            if resp.status_code == 200:
                for item in resp.json().get("results", [])[:3]:
                    results.append({
                        "title": (item.get("title") or "Result")[:240],
                        "url": item.get("url", ""),
                        "published": now_iso, "dateType": "retrieved",
                        "detail": " ".join((item.get("content") or "").split())[:500],
                        "publisher": "Tavily Web",
                    })
        elif provider == "brave":
            resp = httpx.get(
                "https://api.search.brave.com/res/v1/web/search",
                params={"q": query, "count": 4},
                headers={"Accept": "application/json", "X-Subscription-Token": api_key},
                timeout=10.0,
            )
            if resp.status_code == 200:
                for item in resp.json().get("web", {}).get("results", [])[:3]:
                    results.append({
                        "title": (item.get("title") or "Result")[:240],
                        "url": item.get("url", ""),
                        "published": now_iso, "dateType": "retrieved",
                        "detail": " ".join((item.get("description") or "").split())[:500],
                        "publisher": "Brave Search",
                    })
        elif provider == "serper":
            resp = httpx.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                json={"q": query, "num": 4},
                timeout=10.0,
            )
            if resp.status_code == 200:
                for item in resp.json().get("organic", [])[:3]:
                    results.append({
                        "title": (item.get("title") or "Result")[:240],
                        "url": item.get("link", ""),
                        "published": now_iso, "dateType": "retrieved",
                        "detail": " ".join((item.get("snippet") or "").split())[:500],
                        "publisher": "Google (Serper)",
                    })
    except (httpx.HTTPError, ValueError):
        return None
    return [r for r in results if r["url"].startswith(("http://", "https://")) and r["detail"]]


def search_openalex(message):
    query = _sanitized_query(message)
    if not query:
        return []
    try:
        raw = _public_read("https://api.openalex.org/works?search=" + quote(query, safe="") + "&per_page=3")
        works = json.loads(raw)["results"]
    except (KeyError, ValueError, TypeError):
        return []
    results = []
    for work in works[:3]:
        try:
            url = work["id"]
            if not re.fullmatch(r"https://openalex.org/W[0-9]+", url):
                continue
            published = datetime.fromisoformat(work["publication_date"]).date().isoformat()
            abstract = work.get("abstract_inverted_index") or {}
            positions = {pos: word for word, ids in abstract.items() for pos in ids if 0 <= pos < 120}
            detail = " ".join(positions[pos] for pos in sorted(positions))[:600]
            if detail and work["title"]:
                results.append({
                    "title": work["title"][:240], "url": url, "published": published,
                    "detail": detail, "publisher": "OpenAlex",
                })
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return results


def deep_sources(message, config):
    # Run independent overview and primary literature lookups. Add web results when configured.
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [
            pool.submit(search_wikipedia, message), pool.submit(search_openalex, message),
            pool.submit(search_configured_web, message, config),
        ]
        batches = [job.result() or [] for job in jobs]
    seen = set()
    rows = []
    for rank in range(3):
        for batch in batches:
            if rank >= len(batch):
                continue
            item = batch[rank]
            key = item["url"].split("#", 1)[0].rstrip("/")
            if key not in seen:
                seen.add(key)
                rows.append(item)
    return rows[:5]


def find_sources(topic, message, config=None):
    if topic == "deep":
        return deep_sources(message, config)
    configured = search_configured_web(message, config)
    if configured:
        return configured
    if topic == "search":
        return search_wikipedia(message)
    articles = parse_feed(fetch_feed(topic))
    if not articles:
        return []
    keywords = terms(message)
    if not keywords:
        return articles[:3]
    if any(re.search(r"[\u0b80-\u0bff]", word) for word in keywords):
        keywords = keywords | _tamil_to_english_terms(keywords)
    candidates = [
        (len(keywords & terms(article["title"] + " " + article["detail"])), article)
        for article in articles
    ]
    return [article for score, article in sorted(candidates, key=lambda pair: -pair[0]) if score][:3]
