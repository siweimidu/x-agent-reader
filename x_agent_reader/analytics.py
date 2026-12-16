# -*- coding: utf-8 -*-
"""Post analytics for X threads — engagement statistics and reply rankings.

Pure functions over the dict returned by ``x_thread.to_json()``.  No network,
no model calls: everything here is arithmetic on the fields the x_thread
engine already read.

What you get:

- ``stats``: thread post count, total/average/max likes, visible reply count,
  reply authors, reply likes, nested replies, reply depth, quoted count.
- ``top_replies``: replies ranked by likes (and each one's visible reply count).
- ``top_replies_by_replies``: replies ranked by how many visible replies they got.
- ``top_posts``: thread posts ranked by likes.
- ``top_reply_authors``: reply authors ranked by total likes received.

Caveats that the report keeps explicit: the visible reply sample is a floor
(public page only), and "replies received" counts only replies present in the
sample.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List


def _likes(row: dict) -> int:
    try:
        return int(row.get("favorite_count") or 0)
    except (TypeError, ValueError):
        return 0


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _reply_count_map(replies: List[dict]) -> Counter:
    """visible replies received per node (Counts parent pointers)."""
    counts: Counter = Counter()
    for r in replies:
        parent = r.get("parent")
        if parent:
            counts[str(parent)] += 1
    return counts


def _reply_depth_max(replies: List[dict]) -> int:
    by_id = {str(r.get("id")): r for r in replies if r.get("id") is not None}
    memo: Dict[str, int] = {}

    def depth(rid: str) -> int:
        if rid in memo:
            return memo[rid]
        r = by_id.get(rid)
        if not r:
            return 0
        parent = str(r.get("parent") or "")
        if parent in by_id and parent != rid:
            memo[rid] = 1 + depth(parent)
        else:
            memo[rid] = 1
        return memo[rid]

    return max((depth(i) for i in by_id), default=0)


def _shape_reply(r: dict, replies_map: Counter) -> dict:
    likes = _likes(r)
    rc = int(replies_map.get(str(r.get("id")), 0))
    return {
        "id": r.get("id"),
        "author": r.get("author"),
        "url": r.get("url"),
        "text": r.get("text") or "",
        "created_at": r.get("created_at"),
        "likes": likes,
        "replies": rc,
        # One simple, documented heuristic to merge the two numbers:
        # engagement = likes + 2 x visible replies received.
        "engagement": likes + 2 * rc,
    }


def _top_ranked(rows: List[dict], key, top: int) -> List[dict]:
    ordered = sorted(rows, key=key)[: max(0, int(top))]
    for i, row in enumerate(ordered, 1):
        row["rank"] = i
    return ordered


def analyze_thread(thread_json: dict, *, top: int = 10) -> Dict[str, Any]:
    """Build the engagement analysis report for one x_thread JSON dict."""
    if not isinstance(thread_json, dict):
        raise TypeError("analyze_thread expects the x_thread.to_json() dict")
    if "thread_json" in thread_json and isinstance(thread_json["thread_json"], dict):
        thread_json = thread_json["thread_json"]

    posts = thread_json.get("posts") or []
    ancestors = thread_json.get("ancestors") or []
    replies = thread_json.get("replies") or []
    quoted = thread_json.get("quoted") or []
    diag = thread_json.get("diagnostics") or {}
    author = thread_json.get("author")
    start_id = thread_json.get("start_id")

    reply_map = _reply_count_map(replies)
    nested = sum(1 for r in replies if str(r.get("parent") or "") in {str(x.get("id")) for x in replies})
    reply_rows = [_shape_reply(r, reply_map) for r in replies]

    likes_by_reply = _top_ranked(
        [dict(r) for r in reply_rows],
        key=lambda x: (-x["likes"], -x["replies"], str(x["id"])),
        top=top,
    )
    by_replies = _top_ranked(
        [dict(r) for r in reply_rows],
        key=lambda x: (-x["replies"], -x["likes"], str(x["id"])),
        top=top,
    )

    post_rows = []
    for i, p in enumerate(posts):
        post_rows.append({
            "position": i + 1,
            "id": p.get("id"),
            "author": p.get("author"),
            "url": p.get("url"),
            "text": p.get("text") or "",
            "created_at": p.get("created_at"),
            "likes": _likes(p),
        })
    top_posts = _top_ranked(
        [dict(p) for p in post_rows],
        key=lambda x: (-x["likes"], x["position"]),
        top=top,
    )

    by_author: Dict[str, dict] = {}
    for r in reply_rows:
        a = str(r.get("author") or "?")
        cur = by_author.setdefault(a, {"author": a, "replies": 0, "likes": 0, "max_likes": 0})
        cur["replies"] += 1
        cur["likes"] += r["likes"]
        cur["max_likes"] = max(cur["max_likes"], r["likes"])
    top_authors = sorted(by_author.values(), key=lambda x: (-x["likes"], -x["replies"], x["author"]))[:top]
    for i, row in enumerate(top_authors, 1):
        row["rank"] = i

    thread_likes = sum(_likes(p) for p in posts)
    reply_likes = sum(r["likes"] for r in reply_rows)
    n_posts = len(posts)
    n_replies = len(replies)
    stats = {
        "thread_posts": n_posts,
        "thread_ancestors": len(ancestors),
        "thread_likes_total": thread_likes,
        "thread_likes_avg": round(thread_likes / n_posts, 1) if n_posts else 0,
        "thread_likes_max": max([_likes(p) for p in posts], default=0),
        "replies_visible": n_replies,
        "reply_authors": len({str(r.get("author") or "?") for r in replies}),
        "replies_likes_total": reply_likes,
        "replies_likes_avg": round(reply_likes / n_replies, 1) if n_replies else 0,
        "replies_likes_max": max([r["likes"] for r in reply_rows], default=0),
        "nested_replies": nested,
        "reply_depth_max": _reply_depth_max(replies),
        "quoted_posts": len(quoted),
        "excluded": _as_int(thread_json.get("excluded")),
    }

    return {
        "url": f"https://x.com/{author}/status/{start_id}" if author and start_id else None,
        "author": author,
        "root_id": thread_json.get("root_id"),
        "start_id": start_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stats": stats,
        "top_replies": likes_by_reply,
        "top_replies_by_replies": by_replies,
        "top_posts": top_posts,
        "top_reply_authors": top_authors,
        "notes": [
            "回复样本只是公开页可见的部分，是下限不是全部。",
            "replies = 可见回复里 parent 指向该评论的条数（下界）；engagement = likes + 2 * replies。",
            "曝光量 / 转发数未公开，未纳入指标。",
        ],
        "diagnostics": diag,
    }


def _short(text: str, width: int = 70) -> str:
    one = " ".join(str(text or "").split())
    return one if len(one) <= width else one[: width - 1] + "…"


def format_analysis(report: Dict[str, Any]) -> str:
    """Human-readable text report (CLI default output)."""
    s = report.get("stats", {})
    lines = [
        f"📊 X 帖子数据分析 — @{report.get('author') or '?'}",
        f"   {report.get('url') or ''}",
        "",
        "【总览】",
        f"  线程帖数 {s.get('thread_posts', 0)} · 主帖总赞 {s.get('thread_likes_total', 0)} · 均值 {s.get('thread_likes_avg', 0)} · 最高 {s.get('thread_likes_max', 0)}",
        f"  可见回复 {s.get('replies_visible', 0)} 条 · {s.get('reply_authors', 0)} 位作者 · 评论总赞 {s.get('replies_likes_total', 0)} · 均值 {s.get('replies_likes_avg', 0)}",
        f"  嵌套回复 {s.get('nested_replies', 0)} · 最大深度 {s.get('reply_depth_max', 0)} · 引用帖 {s.get('quoted_posts', 0)}",
        "",
    ]
    likes = report.get("top_replies") or []
    if likes:
        lines.append(f"【评论点赞榜 Top {len(likes)}】")
        for r in likes:
            lines.append(
                f"  {r['rank']}. @{r['author']} · 赞 {r['likes']} · 回复 {r['replies']} · {r.get('created_at') or '?'}"
            )
            lines.append(f"     {_short(r.get('text'))}")
        lines.append("")
    byrep = [r for r in (report.get("top_replies_by_replies") or []) if r.get("replies", 0) > 0]
    if byrep:
        lines.append(f"【评论回复榜 Top {len(byrep)}】")
        for r in byrep:
            lines.append(
                f"  {r['rank']}. @{r['author']} · 回复 {r['replies']} · 赞 {r['likes']} · {r.get('created_at') or '?'}"
            )
            lines.append(f"     {_short(r.get('text'))}")
        lines.append("")
    posts = report.get("top_posts") or []
    if len(posts) > 1:
        lines.append("【线程主帖点赞榜】")
        for p in posts:
            lines.append(f"  {p['rank']}. 第 {p['position']} 帖 · 赞 {p['likes']} · {p.get('created_at') or '?'}")
            lines.append(f"     {_short(p.get('text'))}")
        lines.append("")
    authors = report.get("top_reply_authors") or []
    if authors:
        lines.append("【评论者活跃榜】")
        for a in authors[:5]:
            lines.append(f"  {a['rank']}. @{a['author']} · {a['replies']} 条 · 累计赞 {a['likes']} · 最高赞 {a['max_likes']}")
        lines.append("")
    notes = report.get("notes") or []
    if notes:
        lines.append("注: " + " ".join(notes))
    return "\n".join(lines)
