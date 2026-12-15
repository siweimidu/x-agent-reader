# -*- coding: utf-8 -*-
"""Bridge: the x-post-fetch x_thread engine -> an x-agent-reader twitter payload.

x-reader's own twitter fetcher reads one post (oEmbed -> FxTwitter -> Jina -> Playwright).
x-agent-reader is a superset: this module adds the x-post-fetch engine as tier 0
(fetch_method "x_thread").  It reads the author's whole thread (walk up to the
root, down the self-reply chain), other authors' replies, quoted posts, note
full text and X Article full text.

`read_thread_sync(url)` returns the same data-dict shape that
`x_agent_reader.schema.from_twitter()` consumes.
"""

from __future__ import annotations

from typing import Any, Dict, List

from x_agent_reader.fetchers import x_thread


def is_status_url(url: str) -> bool:
    """Whether x_thread can read this input (an X status URL or a bare post id)."""
    try:
        return x_thread.status_target(url) is not None
    except Exception:
        return False


def _all_posts(thread) -> List[dict]:
    return list(thread.posts) + list(thread.ancestors) + list(thread.replies)


def _media_status(thread) -> str:
    for p in _all_posts(thread) + list(thread.quoted):
        if p.get("media") or p.get("media_kinds"):
            return "present"
    return "none"


def _article_status(thread) -> str:
    articles = [p for p in thread.posts if p.get("is_article")]
    if not articles:
        return "none"
    # full_text is set by build() after article_full_text() recovered the body.
    if all(p.get("full_text") for p in articles):
        return "read"
    return "present"


def _quote_status(thread) -> str:
    if not thread.quoted:
        return "none"
    return "read" if all(str(q.get("text") or "").strip() for q in thread.quoted) else "partial"


def read_thread_sync(url: str, *, media: bool = False, direct_network: bool = False) -> Dict[str, Any]:
    """Run the x_thread engine and return a from_twitter()-compatible payload."""
    target = x_thread.status_target(url)
    if target is None:
        raise ValueError(f"not an X status URL or post id: {url}")
    _author_hint, start_id = target

    prev_direct, prev_media = x_thread.DIRECT_NETWORK, x_thread.MEDIA_ENABLED
    x_thread.DIRECT_NETWORK = prev_direct or direct_network
    x_thread.MEDIA_ENABLED = prev_media or media
    try:
        t = x_thread.build(start_id)
        j = x_thread.to_json(t)
        digest = x_thread.render(t)
    finally:
        x_thread.DIRECT_NETWORK, x_thread.MEDIA_ENABLED = prev_direct, prev_media

    posts = j.get("posts") or []
    diag = j.get("diagnostics") or {}
    start_post = next((p for p in posts if p.get("id") == start_id), posts[0] if posts else {})
    chain_ok = bool(diag.get("chain_ok")) and bool(diag.get("start_included"))
    thread_status = "read" if (chain_ok and not diag.get("uncompleted_longform")) else "partial"

    return {
        "text": digest,
        "title": (start_post.get("text") or "")[:100],
        "author": f"@{j.get('author')}" if j.get("author") else "",
        "author_url": f"https://x.com/{j.get('author')}" if j.get("author") else "",
        "url": f"https://x.com/{j.get('author')}/status/{start_id}",
        "post_id": start_id,
        "post_id_verified": bool(diag.get("start_included")),
        "fetch_method": "x_thread",
        "likes": int(start_post.get("favorite_count") or 0),
        "retweets": 0,
        "media_status": _media_status(t),
        "structure_status": "verified" if chain_ok else "unknown",
        "quote_status": _quote_status(t) if chain_ok else "unknown",
        "poll_status": "none",
        "article_status": _article_status(t),
        "thread_marker": len(posts) > 1 or bool(j.get("ancestors")),
        "thread_status": thread_status,
        "thread_posts": len(posts),
        "thread_ancestors": len(j.get("ancestors") or []),
        "thread_replies": len(j.get("replies") or []),
        "thread_quoted": len(j.get("quoted") or []),
        "thread_root_id": j.get("root_id"),
        "thread_diagnostics": diag,
        "thread_json": j,
    }


async def read_thread(url: str, *, media: bool = False, direct_network: bool = False) -> Dict[str, Any]:
    """Async wrapper so the CLI can await it without blocking the event loop."""
    import asyncio

    return await asyncio.to_thread(read_thread_sync, url, media=media, direct_network=direct_network)
