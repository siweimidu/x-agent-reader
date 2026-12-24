# -*- coding: utf-8 -*-
"""fxtwitter API v2 client — no login, no API key, no browser.

Base URL: https://api.fxtwitter.com
Docs:     https://docs.fxembed.com/api/introduction/

Two things that are deliberate and load-bearing:

* Custom User-Agent only.  fxtwitter rejects browser-style UAs
  (``Mozilla/5.0 ...``).  Set ``X_AGENT_READER_FX_UA`` to override; a browser
  UA is replaced with :data:`DEFAULT_UA` so a bad env value cannot get us 403.
* Per-IP quota is ~1000 requests/minute.  When the default transport gets a
  retryable error (403/429/5xx/timeout) the request rotates through the
  proxifly free pool (``x_agent_reader.fetchers.proxy_pool``).

Routes covered (mirrors fxembed ``src/realms/api/routes.ts``):
    /2/status/{id}                    /2/thread/{id}
    /2/conversation/{id}              /2/status/{id}/reposts
    /2/status/{id}/quotes             /2/profile/{handle}
    /2/profile/{handle}/about         /2/profile/{handle}/statuses
    /2/profile/{handle}/articles      /2/profile/{handle}/media
    /2/profile/{handle}/followers     /2/profile/{handle}/following
    /2/trends                         /2/typeahead
    /2/search                         /2/search/users

``/2/search`` and ``/2/typeahead`` answer 503 upstream ("X/Twitter search is
unavailable due to current API limitations").  :func:`search` falls back to
DuckDuckGo / Bing ``site:x.com`` HTML lookups and then reads each hit through
``/2/status/{id}``.
"""

from __future__ import annotations

import html
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import quote, unquote

import requests

from x_agent_reader.fetchers import proxy_pool

FX_BASE = "https://api.fxtwitter.com"
DEFAULT_UA = "XAgentReader/2.2 (+https://github.com/siweimidu/x-agent-reader)"
_BROWSER_UA_MARKS = ("mozilla/", "chrome/", "safari/", "applewebkit", "firefox/", "edg/", "opera/")
_RETRY_STATUS = {403, 408, 425, 429, 451, 500, 502, 503, 504}
_STATUS_URL_RE = re.compile(
    r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/(?:[A-Za-z0-9_]{1,15}|i/web)"
    r"/status(?:es)?/(\d{1,20})"
)
_ID_RE = re.compile(r"^\d{1,20}$")


# ---------------------------------------------------------------------------
# errors
# ---------------------------------------------------------------------------

class FxApiError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        code: Any = None,
        endpoint: Optional[str] = None,
        payload: Any = None,
    ):
        super().__init__(message)
        self.status = status
        self.code = code
        self.endpoint = endpoint
        self.payload = payload


class FxNotFound(FxApiError):
    """404 from fxtwitter: post/user does not exist (never rotated)."""


class FxSearchUnavailable(FxApiError):
    """503 from /2/search or /2/typeahead: upstream API limitation."""


# ---------------------------------------------------------------------------
# environment helpers
# ---------------------------------------------------------------------------

def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    try:
        return float(raw) if raw not in (None, "") else default
    except ValueError:
        return default


def user_agent() -> str:
    """Custom, non-browser User-Agent (fxtwitter blocks Mozilla/5.0)."""
    raw = (os.environ.get("X_AGENT_READER_FX_UA") or "").strip()
    ua = raw or DEFAULT_UA
    low = ua.lower()
    if any(mark in low for mark in _BROWSER_UA_MARKS):
        return DEFAULT_UA
    return ua


def rate_limit_per_min() -> int:
    try:
        return max(1, int(os.environ.get("X_AGENT_READER_FX_RATE_LIMIT") or 1000))
    except ValueError:
        return 1000


# ---------------------------------------------------------------------------
# per-transport sliding-window budget (1000 req/min per IP by default)
# ---------------------------------------------------------------------------

_rate_lock = threading.Lock()
_req_log: Dict[str, List[float]] = {}


def _rate_ok(key: str, limit: int) -> bool:
    now = time.time()
    with _rate_lock:
        stamps = [t for t in _req_log.get(key, []) if now - t < 60.0]
        _req_log[key] = stamps
        return len(stamps) < limit


def _rate_note(key: str) -> None:
    with _rate_lock:
        _req_log.setdefault(key, []).append(time.time())


def reset_rate_budget() -> None:
    with _rate_lock:
        _req_log.clear()


def _default_transport_key() -> str:
    env_map = proxy_pool.env_proxies()
    if env_map:
        return "env:" + str(env_map.get("https") or env_map.get("http"))
    return "direct"


# ---------------------------------------------------------------------------
# core transport: default (env proxy / direct) + proxifly rotation
# ---------------------------------------------------------------------------

def _is_search_unavailable(status: int, payload: Any) -> bool:
    if status != 503:
        return False
    message = str(payload.get("message") if isinstance(payload, dict) else "").lower()
    return "search" in message and ("unavailable" in message or "limitation" in message)


def _rotated_get(
    url: str,
    params: Optional[Dict[str, Any]] = None,
    *,
    timeout: Optional[float] = None,
    headers: Optional[Dict[str, str]] = None,
) -> requests.Response:
    """GET with default transport first (auto) or proxifly pool first (always)."""
    timeout = timeout if timeout is not None else _env_float("X_AGENT_READER_FX_TIMEOUT", 15.0)
    headers = headers or {"User-Agent": user_agent(), "Accept": "application/json"}
    clean = {k: v for k, v in (params or {}).items() if v is not None and v != ""}

    pool = None if proxy_pool.mode() == "off" else proxy_pool.get_pool()
    pool_tries = 0 if pool is None else max(0, int(_env_float("X_AGENT_READER_PROXY_MAX_TRIES", 4)))
    order: List[str] = []
    if proxy_pool.mode() == "always" and pool_tries:
        order = ["pool"] * pool_tries + ["default"]
    else:
        order = ["default"] + ["pool"] * pool_tries

    used: set = set()
    last_err: Optional[FxApiError] = None
    limit = rate_limit_per_min()

    for kind in order:
        if kind == "default":
            proxies = None  # requests trusts env proxies (Clash etc.)
            key = "default:" + _default_transport_key()
            purl = None
        else:
            assert pool is not None
            purl = pool.pick_one(exclude=used)
            if purl is None and not used:
                try:
                    pool.load(refresh_if_empty=True, refresh_if_stale=True)
                except Exception:
                    pass
                purl = pool.pick_one(exclude=used)
            if purl is None:
                continue
            used.add(purl)
            proxies = proxy_pool.proxies_for(purl)
            key = purl

        if not _rate_ok(key, limit):
            last_err = FxApiError(
                f"local budget exhausted ({limit}/min) for {key}", status=429, endpoint=url
            )
            if kind == "pool" and purl:
                pool.report_failure(purl, ttl=30)
            continue
        _rate_note(key)

        try:
            resp = requests.get(url, params=clean, headers=headers, timeout=timeout, proxies=proxies)
        except requests.RequestException as exc:
            last_err = FxApiError(
                f"{type(exc).__name__}: {exc}", status=None, endpoint=url
            )
            if kind == "pool" and purl:
                pool.report_failure(purl)
            continue

        status = resp.status_code
        if status == 200 or status == 204:
            if kind == "pool" and purl:
                pool.report_success(purl)
            return resp

        try:
            payload = resp.json()
        except ValueError:
            payload = None
        code = payload.get("code") if isinstance(payload, dict) else None
        message = payload.get("message") if isinstance(payload, dict) else ""
        err = FxApiError(
            f"HTTP {status} {url}: {message or resp.text[:200]}",
            status=status,
            code=code,
            endpoint=url,
            payload=payload,
        )
        if status == 404:
            raise FxNotFound(str(err), status=status, code=code, endpoint=url, payload=payload)
        if _is_search_unavailable(status, payload):
            raise FxSearchUnavailable(str(err), status=status, code=code, endpoint=url, payload=payload)
        last_err = err
        if kind == "pool" and purl:
            pool.report_failure(purl)
        if status in _RETRY_STATUS:
            continue
        raise err

    if last_err is not None:
        raise last_err
    raise FxApiError(f"All transports failed for {url}", endpoint=url)


def _get_json(
    path: str,
    params: Optional[Dict[str, Any]] = None,
    *,
    timeout: Optional[float] = None,
) -> Dict[str, Any]:
    url = path if path.startswith("http") else FX_BASE + path
    resp = _rotated_get(url, params, timeout=timeout)
    if resp.status_code == 204:
        return {"code": 200, "results": [], "cursor": {"bottom": None}, "not_modified": True}
    try:
        data = resp.json()
    except ValueError as exc:
        raise FxApiError("fxtwitter returned a non-JSON body", status=200, endpoint=url) from exc
    if not isinstance(data, dict):
        raise FxApiError("fxtwitter returned a non-object JSON body", status=200, endpoint=url)
    return data


# ---------------------------------------------------------------------------
# article + post shaping
# ---------------------------------------------------------------------------

_BLOCK_PREFIX = {
    "header-one": "# ",
    "header-two": "## ",
    "header-three": "### ",
    "header-four": "#### ",
    "unordered-list-item": "- ",
    "ordered-list-item": "1. ",
    "blockquote": "> ",
}


def _entity_lookup(entity_map: Any, key: Any) -> Optional[Dict[str, Any]]:
    if isinstance(entity_map, list):
        # Draft.js raw: entityRanges.key is the list index; items also carry "key".
        try:
            index = int(key)
        except (TypeError, ValueError):
            index = None
        if index is not None and 0 <= index < len(entity_map):
            item = entity_map[index]
            if isinstance(item, dict):
                value = item.get("value")
                return value if isinstance(value, dict) else item
        for item in entity_map:
            if isinstance(item, dict) and str(item.get("key")) == str(key):
                value = item.get("value")
                return value if isinstance(value, dict) else item
        return None
    if isinstance(entity_map, dict):
        value = entity_map.get(str(key)) or entity_map.get(key)
        if isinstance(value, dict) and isinstance(value.get("value"), dict):
            value = value["value"]
        return value if isinstance(value, dict) else None
    return None


def render_article(article: Any) -> str:
    """Render an fxtwitter article object (Draft.js blocks + entityMap) to text."""
    if not isinstance(article, dict):
        return ""
    content = article.get("content") if isinstance(article.get("content"), dict) else {}
    blocks = content.get("blocks") if isinstance(content.get("blocks"), list) else []
    entity_map = content.get("entityMap") if content.get("entityMap") is not None else []
    parts: List[str] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        text = str(block.get("text") or "")
        btype = str(block.get("type") or "unstyled")
        urls: List[str] = []
        media_urls: List[str] = []
        for entity_range in block.get("entityRanges") or []:
            if not isinstance(entity_range, dict):
                continue
            entity = _entity_lookup(entity_map, entity_range.get("key"))
            if not entity:
                continue
            etype = str(entity.get("type") or "").upper()
            data = entity.get("data") if isinstance(entity.get("data"), dict) else {}
            if etype == "LINK" or data.get("url"):
                url = str(data.get("url") or "").strip()
                if url and url not in text and url not in urls:
                    urls.append(url)
            elif etype in ("IMAGE", "MEDIA", "PHOTO", "VIDEO"):
                for field in ("src", "url", "preview_image_url"):
                    value = str(data.get(field) or "").strip()
                    if value and value not in media_urls:
                        media_urls.append(value)
        line = text.strip()
        if line:
            parts.append(_BLOCK_PREFIX.get(btype, "") + line)
        # Attach link targets under the block that references them.
        parts.extend(urls)
        parts.extend(media_urls)
    body = "\n\n".join(p for p in parts if p)
    title = str(article.get("title") or "").strip()
    if title and body:
        return f"{title}\n\n{body}"
    return body or title


def article_to_text(article: Any) -> str:
    return render_article(article)


def full_text(tweet: Any, *, include_quoted: bool = False) -> str:
    """Post text + full X Article body (+ optional quoted post text)."""
    if not isinstance(tweet, dict):
        return ""
    text = tweet.get("text") if isinstance(tweet.get("text"), str) else ""
    article = tweet.get("article")
    if isinstance(article, dict) and article:
        art = render_article(article)
        if art and art not in text:
            text = (text + "\n\n" + art).strip()
    if include_quoted and isinstance(tweet.get("quote"), dict):
        quote_tweet = tweet["quote"]
        quote_text = full_text(quote_tweet, include_quoted=False)
        if quote_text:
            quote_author = ((quote_tweet.get("author") or {}).get("screen_name") or "").strip()
            marker = f"[Quoted post by @{quote_author}]" if quote_author else "[Quoted post]"
            text = f"{text}\n\n{marker}\n{quote_text}".strip()
    return text


def shape_status(tweet: Any) -> Dict[str, Any]:
    """Compact, stable view of one status object from any v2 endpoint."""
    if not isinstance(tweet, dict):
        return {}
    author = tweet.get("author") if isinstance(tweet.get("author"), dict) else {}
    article = tweet.get("article") if isinstance(tweet.get("article"), dict) else None
    media = tweet.get("media") if isinstance(tweet.get("media"), dict) else None
    quote_tweet = tweet.get("quote") if isinstance(tweet.get("quote"), dict) else None
    media_out = None
    if media:
        media_out = {
            "photos": len(media.get("photos") or []),
            "videos": len(media.get("videos") or []),
            "external": media.get("external"),
        }
    quote_out = None
    if quote_tweet:
        quote_out = {
            "id": str(quote_tweet.get("id") or ""),
            "author": ((quote_tweet.get("author") or {}).get("screen_name") or ""),
            "text": full_text(quote_tweet),
            "has_article": bool(quote_tweet.get("article")),
        }
    return {
        "id": str(tweet.get("id") or ""),
        "url": tweet.get("url") or "",
        "author": author.get("screen_name") or "",
        "author_id": str(author.get("id") or ""),
        "author_name": author.get("name") or "",
        "created_at": tweet.get("created_at") or "",
        "created_timestamp": tweet.get("created_timestamp"),
        "lang": tweet.get("lang"),
        "text": full_text(tweet),
        "stats": {k: tweet.get(k) for k in ("views", "likes", "bookmarks", "replies", "reposts", "quotes")},
        "article": (
            {
                "id": str(article.get("id") or ""),
                "title": article.get("title") or "",
                "chars": len(render_article(article)),
            }
            if article
            else None
        ),
        "media": media_out,
        "quote": quote_out,
        "is_note_tweet": bool(tweet.get("is_note_tweet")),
    }


def _clean_id(post_or_url: Any) -> str:
    raw = str(post_or_url or "").strip()
    match = re.search(r"/status(?:es)?/(\d{1,20})", raw)
    if match:
        return match.group(1)
    match = _ID_RE.match(raw)
    if match:
        return raw
    raise ValueError(f"Not an X post id or status URL: {post_or_url!r}")


def _clean_handle(handle_or_url: Any) -> str:
    raw = str(handle_or_url or "").strip()
    if raw.startswith("id:") and _ID_RE.match(raw[3:]):
        return raw
    match = re.search(r"(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})(?:[/?#]|$)", raw)
    if match and match.group(1).lower() not in ("i", "home", "search", "explore", "intent", "settings"):
        return match.group(1)
    raw = raw.lstrip("@").strip()
    if raw.startswith("id:") and _ID_RE.match(raw[3:]):
        return raw
    if re.fullmatch(r"[A-Za-z0-9_]{1,15}", raw):
        return raw
    raise ValueError(f"Not an X handle, id:<numeric>, or profile URL: {handle_or_url!r}")


def _quote_handle(handle: str) -> str:
    return quote(handle, safe=":")


# ---------------------------------------------------------------------------
# endpoints — posts
# ---------------------------------------------------------------------------

def status(
    post_id: Any,
    *,
    about_account: bool = False,
    captions: bool = False,
    timeout: Optional[float] = None,
) -> Dict[str, Any]:
    """GET /2/status/{id} — one post, full article/reply-quote payload + counts."""
    sid = _clean_id(post_id)
    params: Dict[str, Any] = {}
    if about_account:
        params["about_account"] = "true"
    if captions:
        params["captions"] = "true"
    return _get_json(f"/2/status/{sid}", params, timeout=timeout)


def thread(post_id: Any, *, timeout: Optional[float] = None) -> Dict[str, Any]:
    """GET /2/thread/{id} — same as status but with the conversation thread."""
    sid = _clean_id(post_id)
    return _get_json(f"/2/thread/{sid}", {}, timeout=timeout)


def conversation(
    post_id: Any,
    *,
    ranking: str = "likes",
    pages: int = 1,
    cursor: Optional[str] = None,
    timeout: Optional[float] = None,
) -> Dict[str, Any]:
    """GET /2/conversation/{id} — full thread chain + replies, cursor-paginated."""
    sid = _clean_id(post_id)
    if ranking not in ("likes", "recency"):
        raise ValueError("ranking must be 'likes' or 'recency'")
    cur = cursor
    raw_pages: List[Dict[str, Any]] = []
    replies: List[Dict[str, Any]] = []
    last: Dict[str, Any] = {}
    for _ in range(max(1, pages)):
        params: Dict[str, Any] = {"ranking_mode": ranking}
        if cur:
            params["cursor"] = cur
        data = _get_json(f"/2/conversation/{sid}", params, timeout=timeout)
        raw_pages.append(data)
        last = data
        page_replies = data.get("replies") if isinstance(data.get("replies"), list) else []
        replies.extend(page_replies)
        cur = (data.get("cursor") or {}).get("bottom")
        if not cur or not page_replies:
            break
    out = dict(last)
    out["replies"] = replies
    out["cursor"] = {"bottom": cur}
    out["pages"] = len(raw_pages)
    return out


def _paged_results(
    path: str,
    *,
    count: int = 20,
    pages: int = 1,
    cursor: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
    timeout: Optional[float] = None,
) -> Dict[str, Any]:
    cur = cursor
    results: List[Any] = []
    raw_pages: List[Dict[str, Any]] = []
    last: Dict[str, Any] = {}
    for _ in range(max(1, pages)):
        params: Dict[str, Any] = {"count": max(1, int(count))}
        if cur:
            params["cursor"] = cur
        if extra:
            params.update(extra)
        data = _get_json(path, params, timeout=timeout)
        raw_pages.append(data)
        last = data
        page_results = data.get("results") if isinstance(data.get("results"), list) else []
        results.extend(page_results)
        cur = (data.get("cursor") or {}).get("bottom")
        if not cur or not page_results:
            break
    out = dict(last)
    out["results"] = results
    out["cursor"] = {"bottom": cur}
    out["pages"] = len(raw_pages)
    return out


def status_reposts(
    post_id: Any, *, pages: int = 1, count: int = 20, cursor: Optional[str] = None
) -> Dict[str, Any]:
    """GET /2/status/{id}/reposts — users who reposted this post."""
    return _paged_results(
        f"/2/status/{_clean_id(post_id)}/reposts", count=count, pages=pages, cursor=cursor
    )


def status_quotes(
    post_id: Any, *, pages: int = 1, count: int = 20, cursor: Optional[str] = None
) -> Dict[str, Any]:
    """GET /2/status/{id}/quotes — quote posts (same shape as /2/search)."""
    return _paged_results(
        f"/2/status/{_clean_id(post_id)}/quotes", count=count, pages=pages, cursor=cursor
    )


# ---------------------------------------------------------------------------
# endpoints — profiles
# ---------------------------------------------------------------------------

def profile(handle: Any, *, about: bool = False, timeout: Optional[float] = None) -> Dict[str, Any]:
    """GET /2/profile/{handle} or /2/profile/{handle}/about.

    ``handle`` accepts ``jack``, ``@jack``, ``id:12`` or an x.com profile URL.
    When a bare handle 404s but an id is known, callers can pass ``id:<id>``.
    """
    h = _clean_handle(handle)
    path = f"/2/profile/{_quote_handle(h)}"
    if about:
        path += "/about"
    return _get_json(path, {}, timeout=timeout)


def profile_statuses(
    handle: Any,
    *,
    pages: int = 1,
    count: int = 20,
    cursor: Optional[str] = None,
    since: Optional[int] = None,
) -> Dict[str, Any]:
    """GET /2/profile/{handle}/statuses — paginated timeline."""
    h = _clean_handle(handle)
    extra = {"since": since} if since is not None else None
    return _paged_results(
        f"/2/profile/{_quote_handle(h)}/statuses",
        count=count,
        pages=pages,
        cursor=cursor,
        extra=extra,
    )


def profile_articles(
    handle: Any, *, pages: int = 1, count: int = 20, cursor: Optional[str] = None
) -> Dict[str, Any]:
    """GET /2/profile/{handle}/articles — paginated list of X Articles."""
    h = _clean_handle(handle)
    return _paged_results(
        f"/2/profile/{_quote_handle(h)}/articles", count=count, pages=pages, cursor=cursor
    )


def profile_media(
    handle: Any, *, pages: int = 1, count: int = 20, cursor: Optional[str] = None
) -> Dict[str, Any]:
    """GET /2/profile/{handle}/media — paginated media timeline."""
    h = _clean_handle(handle)
    return _paged_results(
        f"/2/profile/{_quote_handle(h)}/media", count=count, pages=pages, cursor=cursor
    )


def profile_followers(
    handle: Any, *, pages: int = 1, count: int = 20, cursor: Optional[str] = None
) -> Dict[str, Any]:
    """GET /2/profile/{handle}/followers — cursor-paginated user list."""
    h = _clean_handle(handle)
    return _paged_results(
        f"/2/profile/{_quote_handle(h)}/followers", count=count, pages=pages, cursor=cursor
    )


def profile_following(
    handle: Any, *, pages: int = 1, count: int = 20, cursor: Optional[str] = None
) -> Dict[str, Any]:
    """GET /2/profile/{handle}/following — cursor-paginated user list."""
    h = _clean_handle(handle)
    return _paged_results(
        f"/2/profile/{_quote_handle(h)}/following", count=count, pages=pages, cursor=cursor
    )


# ---------------------------------------------------------------------------
# endpoints — trends / search / typeahead
# ---------------------------------------------------------------------------

def trends(*, kind: str = "trending", count: int = 20, timeout: Optional[float] = None) -> Dict[str, Any]:
    """GET /2/trends — Explore timeline. Upstream currently accepts only type=trending."""
    if kind != "trending":
        raise ValueError("fxtwitter /2/trends currently accepts only type='trending'")
    return _get_json("/2/trends", {"type": kind, "count": max(1, min(50, int(count)))}, timeout=timeout)


def typeahead(query: str, *, timeout: Optional[float] = None) -> Dict[str, Any]:
    """GET /2/typeahead — autocomplete (upstream returns 503 today)."""
    q = str(query or "").strip()
    if not q:
        raise ValueError("query is empty")
    return _get_json("/2/typeahead", {"q": q}, timeout=timeout)


def search(
    query: str,
    *,
    feed: str = "latest",
    count: int = 20,
    pages: int = 1,
    cursor: Optional[str] = None,
    fallback: bool = True,
    handles: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """GET /2/search, falling back when upstream is 503.

    Fallback order:
      1. ``handles`` given -> keyword filter over each handle's v2 timeline.
      2. DuckDuckGo / Bing HTML ``site:x.com`` lookup -> /2/status/{id}.
    """
    q = str(query or "").strip()
    if not q:
        raise ValueError("query is empty")
    handle_list = [h for h in (handles or []) if str(h).strip()]
    if handle_list:
        return search_in_timeline(handle_list, q, pages=max(pages, 3), count=min(100, max(count, 50)))
    params = {"q": q, "feed": feed}
    try:
        return _paged_results("/2/search", count=count, pages=pages, cursor=cursor, extra=params)
    except FxSearchUnavailable as exc:
        if not fallback:
            raise
        return search_fallback(q, count=count, reason=str(exc))


def search_in_timeline(
    handles: Iterable[str],
    query: str,
    *,
    pages: int = 3,
    count: int = 50,
) -> Dict[str, Any]:
    """Keyword filter over one or more profile timelines (works while /2/search is 503)."""
    handle_list = [str(h).strip() for h in handles if str(h).strip()]
    if not handle_list:
        raise ValueError("no handles given")
    terms = [t for t in re.split(r"\s+", str(query or "").strip().lower()) if t]
    if not terms:
        raise ValueError("query is empty")
    results: List[Dict[str, Any]] = []
    seen = set()
    errors: Dict[str, str] = {}
    pages_read: Dict[str, int] = {}
    for handle in handle_list:
        try:
            data = profile_statuses(handle, pages=pages, count=count)
        except FxApiError as exc:
            errors[handle] = str(exc)
            continue
        batch = data.get("results") or []
        pages_read[handle] = len(batch)
        for post in batch:
            if not isinstance(post, dict):
                continue
            pid = str(post.get("id") or "")
            if pid in seen:
                continue
            if all(term in full_text(post).lower() for term in terms):
                seen.add(pid)
                results.append(post)
    results.sort(key=lambda t: t.get("created_timestamp") or 0, reverse=True)
    return {
        "code": 200,
        "source": "timeline_filter",
        "query": query,
        "handles": handle_list,
        "results": results,
        "cursor": {"bottom": None},
        "pages": pages,
        "read_per_handle": pages_read,
        "errors": errors,
        "reason": "keyword filter over /2/profile/{handle}/statuses (search endpoint is 503 upstream)",
    }


def search_users(
    query: str, *, count: int = 20, pages: int = 1, cursor: Optional[str] = None
) -> Dict[str, Any]:
    """GET /2/search/users (upstream returns 503 today; kept for completeness)."""
    q = str(query or "").strip()
    if not q:
        raise ValueError("query is empty")
    return _paged_results("/2/search/users", count=count, pages=pages, cursor=cursor, extra={"q": q})


# ---------------------------------------------------------------------------
# search fallback: DuckDuckGo / Bing HTML  ->  /2/status/{id}
# ---------------------------------------------------------------------------

def _search_engines(query: str) -> List[tuple]:
    site_query = query if "site:" in query.lower() else f"site:x.com {query}"
    return [
        (
            "duckduckgo",
            "https://html.duckduckgo.com/html/",
            {"q": site_query},
        ),
        (
            "bing",
            "https://www.bing.com/search",
            {"q": site_query, "count": "30"},
        ),
    ]


def _extract_status_ids(text: str) -> List[str]:
    unescaped = html.unescape(unquote(text))
    seen = set()
    ids: List[str] = []
    for match in _STATUS_URL_RE.finditer(unescaped):
        sid = match.group(1)
        if sid not in seen:
            seen.add(sid)
            ids.append(sid)
    return ids


def _api_search_ids(query: str, count: int = 20, timeout: float = 15.0) -> List[str]:
    """Optional BYO-key web search providers (Brave / Exa / Tavily) -> status ids.

    Reads ``BRAVE_API_KEY`` (or ``BRAVE_SEARCH_API_KEY``), ``EXA_API_KEY`` and
    ``TAVILY_API_KEY`` from the environment; unset providers are skipped.
    """
    ids: List[str] = []

    def _collect(urls: Iterable[Any]) -> None:
        for url in urls:
            if not isinstance(url, str) or not url:
                continue
            for sid in _extract_status_ids(url):
                if sid not in ids:
                    ids.append(sid)

    brave_key = (os.environ.get("BRAVE_API_KEY") or os.environ.get("BRAVE_SEARCH_API_KEY") or "").strip()
    if brave_key:
        try:
            resp = requests.get(
                "https://api.search.brave.com/res/v1/web/search",
                params={"q": query, "count": max(1, min(20, int(count)))},
                headers={
                    "X-Subscription-Token": brave_key,
                    "Accept": "application/json",
                    "User-Agent": user_agent(),
                },
                timeout=timeout,
            )
            if resp.status_code == 200:
                data = resp.json()
                web = data.get("web") if isinstance(data, dict) else {}
                results = web.get("results") if isinstance(web, dict) else []
                _collect(it.get("url", "") for it in (results or []) if isinstance(it, dict))
        except (requests.RequestException, ValueError):
            pass

    exa_key = (os.environ.get("EXA_API_KEY") or "").strip()
    if exa_key and not ids:
        try:
            resp = requests.post(
                "https://api.exa.ai/search",
                headers={"x-api-key": exa_key, "Content-Type": "application/json"},
                json={"query": query, "numResults": max(1, min(50, int(count))), "type": "auto"},
                timeout=timeout,
            )
            if resp.status_code == 200:
                data = resp.json()
                results = data.get("results") if isinstance(data, dict) else []
                _collect(it.get("url", "") for it in (results or []) if isinstance(it, dict))
        except (requests.RequestException, ValueError):
            pass

    tavily_key = (os.environ.get("TAVILY_API_KEY") or "").strip()
    if tavily_key and not ids:
        try:
            resp = requests.post(
                "https://api.tavily.com/search",
                headers={
                    "Authorization": f"Bearer {tavily_key}",
                    "Content-Type": "application/json",
                },
                json={"query": query, "max_results": max(1, min(20, int(count)))},
                timeout=timeout,
            )
            if resp.status_code == 200:
                data = resp.json()
                results = data.get("results") if isinstance(data, dict) else []
                _collect(it.get("url", "") for it in (results or []) if isinstance(it, dict))
        except (requests.RequestException, ValueError):
            pass

    return ids


def _html_search(query: str, timeout: float = 15.0) -> List[str]:
    headers = {
        "User-Agent": user_agent(),
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.8",
    }
    for name, url, params in _search_engines(query):
        try:
            resp = _rotated_get(url, params, timeout=timeout, headers=headers)
        except FxApiError:
            continue
        if resp.status_code != 200:
            continue
        ids = _extract_status_ids(resp.text or "")
        if ids:
            return ids
    return []


def search_fallback(query: str, *, count: int = 20, reason: str = "") -> Dict[str, Any]:
    """Keyword search without /2/search: BYO-key APIs -> HTML engines -> /2/status/{id}."""
    site_query = query if "site:" in query.lower() else f"{query} site:x.com"
    source = "web_search_api"
    ids = _api_search_ids(site_query, count=count)[: max(1, int(count))]
    if not ids:
        source = "web_search_fallback"
        ids = _html_search(site_query)[: max(1, int(count))]
    results: List[Dict[str, Any]] = []
    if ids:
        workers = min(4, len(ids))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(status, sid): sid for sid in ids}
            for fut in as_completed(futures):
                try:
                    payload = fut.result()
                except FxApiError:
                    continue
                tweet = payload.get("status") if isinstance(payload.get("status"), dict) else None
                if tweet:
                    results.append(tweet)
        order = {sid: i for i, sid in enumerate(ids)}
        results.sort(key=lambda t: order.get(str(t.get("id") or ""), len(ids)))
    return {
        "code": 200,
        "source": source,
        "query": query,
        "results": results,
        "cursor": {"bottom": None},
        "pages": 1,
        "reason": reason,
        "hint": "No web results? Use: x-agent-reader x search <query> --from <handle[,handle]> "
                "(keyword filter over /2/profile/{handle}/statuses).",
    }
