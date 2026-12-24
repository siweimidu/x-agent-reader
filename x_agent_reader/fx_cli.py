# -*- coding: utf-8 -*-
"""CLI surface for fxtwitter v2 (`x-agent-reader x ...`) and the proxy pool."""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple

from x_agent_reader.fetchers import fx_api, proxy_pool

X_HELP = """
x-agent-reader x — fxtwitter API v2: search X posts first, then read them (no login, no key, no browser)

Usage:
    x-agent-reader x search <query> [--count N] [--pages N] [--feed latest|top|media] [--from h1,h2] [--full]
                                Search X posts -> full text, author, stats (keyless; HTML engines / --from timeline filter on 503)
    x-agent-reader x status <id|url> [--about-account] [--captions]
    x-agent-reader x thread <id|url>
    x-agent-reader x conversation <id|url> [--pages N] [--ranking likes|recency]
    x-agent-reader x profile <handle|id:ID|url> [--about]
    x-agent-reader x statuses <handle|id:ID|url> [--pages N] [--count N] [--cursor C] [--since TS]
    x-agent-reader x articles <handle|id:ID|url> [--pages N] [--count N]
    x-agent-reader x media <handle|id:ID|url> [--pages N] [--count N]
    x-agent-reader x followers <handle|id:ID|url> [--pages N] [--count N]
    x-agent-reader x following <handle|id:ID|url> [--pages N] [--count N]
    x-agent-reader x reposts <id|url> [--pages N] [--count N]
    x-agent-reader x quotes <id|url> [--pages N] [--count N]
    x-agent-reader x trends [--count N]
    x-agent-reader x typeahead <query>

Add --json to any command for the raw machine-readable payload.
Add --full to list/search commands to print each post's complete text (not a 140-char snippet).
Proxy pool:  x-agent-reader proxy status|refresh|test [--json]
"""

PROXY_HELP = """
x-agent-reader proxy — proxifly free-proxy pool used when fxtwitter throttles the local IP

Usage:
    x-agent-reader proxy status [--json]
    x-agent-reader proxy refresh [--json]
    x-agent-reader proxy test [--count 4] [--timeout 8] [--json]

Env:
    X_AGENT_READER_PROXY_MODE=auto|always|off
    X_AGENT_READER_PROXY_LIST=<local proxifly-json>
    X_AGENT_READER_PROXY_CACHE=<cache path>
"""

_VALUE_FLAGS = {
    "--pages", "--count", "--cursor", "--since", "--ranking", "--feed",
    "--top", "--timeout", "--limit", "--from",
}
_BOOL_FLAGS = {"--about", "--about-account", "--captions", "--refresh", "--full"}


def _usage(message: str, json_output: bool = False) -> None:
    if json_output:
        print(json.dumps({"ok": False, "error": message, "error_type": "UsageError"}, ensure_ascii=False))
    else:
        print(f"❌ {message}", file=sys.stderr)
    raise SystemExit(1)


def _parse_opts(args: List[str], json_output: bool = False) -> Tuple[Dict[str, Any], List[str]]:
    opts: Dict[str, Any] = {}
    pos: List[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg.startswith("--"):
            name, eq, value = arg.partition("=")
            key = name[2:].replace("-", "_")
            if name in _VALUE_FLAGS:
                if not eq:
                    if i + 1 >= len(args):
                        _usage(f"Missing value after {name}", json_output)
                    value = args[i + 1]
                    i += 1
                opts[key] = value
            elif name in _BOOL_FLAGS:
                opts[key] = True
            elif name == "--help":
                opts["help"] = True
            else:
                _usage(f"Unknown option: {name}", json_output)
        else:
            pos.append(arg)
        i += 1
    return opts, pos


def _int_opt(opts: Dict[str, Any], key: str, default: int, lo: int, hi: int, json_output: bool) -> int:
    raw = opts.get(key)
    if raw is None:
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        _usage(f"--{key.replace('_', '-')} must be an integer", json_output)
    if not lo <= value <= hi:
        _usage(f"--{key.replace('_', '-')} must be between {lo} and {hi}", json_output)
    return value


def _emit(payload: Dict[str, Any], json_output: bool, text: str = "") -> None:
    if json_output:
        ok = True
        if isinstance(payload, dict) and payload.get("ok") is False:
            ok = False
        out = payload if "ok" in payload else {"ok": ok, "source": "fxtwitter-v2", **payload}
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif text:
        print(text)


def _stats_line(post: Dict[str, Any]) -> str:
    stats = post.get("stats") or {}
    parts = [f"{k}={stats.get(k)}" for k in ("views", "likes", "bookmarks", "replies", "reposts", "quotes")
             if stats.get(k) is not None]
    return " · ".join(parts)


def _format_post(post: Dict[str, Any]) -> str:
    s = fx_api.shape_status(post)
    head = s.get("url") or f"https://x.com/{s.get('author')}/status/{s.get('id')}"
    meta = f"@{s.get('author')} · {s.get('created_at')}" if s.get("author") else str(s.get("created_at") or "")
    lines = [head, meta]
    stats = _stats_line(s)
    if stats:
        lines.append(stats)
    if s.get("article"):
        art = s["article"]
        lines.append(f"[Article] {art.get('title')} ({art.get('chars')} chars)")
    lines.append("")
    lines.append(s.get("text") or "")
    return "\n".join(lines)


def _format_post_list(results: List[Any], empty: str = "(empty)", full: bool = False) -> str:
    if not results:
        return empty
    blocks = []
    for post in results:
        if not isinstance(post, dict):
            continue
        if "screen_name" in post and "text" not in post:
            blocks.append(
                f"@{post.get('screen_name')} · {post.get('name') or ''} · followers={post.get('followers', 0)}"
            )
            continue
        if full:
            blocks.append(_format_post(post))
            continue
        s = fx_api.shape_status(post)
        snippet = (s.get("text") or "").replace("\n", " ")[:140]
        blocks.append(
            f"{s.get('id')} · @{s.get('author')} · {_stats_line(s)} · {sentence(snippet)}"
        )
    return "\n".join(blocks)


def sentence(text: str) -> str:
    return text.strip()


def _handle_x(args: List[str], json_output: bool) -> None:
    opts, pos = _parse_opts(args, json_output)
    if opts.get("help") or not pos:
        print(X_HELP)
        return
    endpoint = pos[0].lower()
    rest = pos[1:]
    pages = _int_opt(opts, "pages", 1, 1, 50, json_output)
    count = _int_opt(opts, "count", 20, 1, 100, json_output)

    def need_target() -> str:
        if not rest:
            _usage(f"'x {endpoint}' needs a target (post id/url or handle)", json_output)
        return rest[0]

    try:
        if endpoint in ("status", "post"):
            target = need_target()
            data = fx_api.status(
                target,
                about_account=bool(opts.get("about_account")),
                captions=bool(opts.get("captions")),
            )
            tweet = data.get("status") if isinstance(data, dict) else None
            text = _format_post(tweet) if isinstance(tweet, dict) else "(no status in payload)"
            _emit({"code": 200, "endpoint": "status", "post": fx_api.shape_status(tweet), "data": data},
                  json_output, text)
            return

        if endpoint == "thread":
            target = need_target()
            data = fx_api.thread(target)
            thread_posts = data.get("thread") if isinstance(data.get("thread"), list) else []
            if not thread_posts and isinstance(data.get("status"), dict):
                thread_posts = [data["status"]]
            blocks = [_format_post(p) for p in thread_posts if isinstance(p, dict)]
            _emit({"code": 200, "endpoint": "thread",
                   "posts": [fx_api.shape_status(p) for p in thread_posts if isinstance(p, dict)],
                   "data": data}, json_output, "\n\n---\n\n".join(blocks) or _format_post(data.get("status") or {}))
            return

        if endpoint == "conversation":
            target = need_target()
            ranking = str(opts.get("ranking") or "likes")
            data = fx_api.conversation(target, ranking=ranking, pages=pages)
            replies = data.get("replies") if isinstance(data.get("replies"), list) else []
            head = _format_post(data.get("status") or {})
            chunks = [head]
            if data.get("thread"):
                chunks.append(f"── thread posts: {len(data.get('thread') or [])} ──")
            chunks.append(f"── replies: {len(replies)} (ranking={ranking}) ──")
            for reply in replies[:30]:
                if isinstance(reply, dict):
                    chunks.append(_format_post(reply))
            _emit({"code": 200, "endpoint": "conversation",
                   "data": data}, json_output, "\n\n".join(chunks))
            return

        if endpoint == "profile":
            target = need_target()
            data = fx_api.profile(target, about=bool(opts.get("about")))
            if opts.get("about"):
                text = json.dumps(data.get("about_account") or data, ensure_ascii=False, indent=2)
            else:
                user = data.get("user") if isinstance(data.get("user"), dict) else {}
                lines = [f"@{user.get('screen_name')} — {user.get('name') or ''}",
                         str(user.get("description") or "")]
                bits = [f"{k}={user.get(k)}" for k in ("followers", "following", "statuses", "media_count", "likes")
                        if user.get(k) is not None]
                lines.append(" · ".join(bits))
                for key in ("location", "website", "joined", "id"):
                    if user.get(key):
                        lines.append(f"{key}: {user[key]}")
                text = "\n".join(lines)
            _emit({"code": 200, "endpoint": "profile", "data": data}, json_output, text)
            return

        timeline_map = {
            "statuses": fx_api.profile_statuses,
            "timeline": fx_api.profile_statuses,
            "articles": fx_api.profile_articles,
            "media": fx_api.profile_media,
            "followers": fx_api.profile_followers,
            "following": fx_api.profile_following,
        }
        if endpoint in timeline_map:
            target = need_target()
            func = timeline_map[endpoint]
            kwargs: Dict[str, Any] = {"pages": pages, "count": count, "cursor": opts.get("cursor")}
            if endpoint in ("statuses", "timeline") and opts.get("since") is not None:
                try:
                    kwargs["since"] = int(opts["since"])
                except ValueError:
                    _usage("--since must be a Unix timestamp", json_output)
            data = func(target, **kwargs)
            results = data.get("results") if isinstance(data.get("results"), list) else []
            _emit({"code": 200, "endpoint": endpoint, "results": results,
                   "cursor": data.get("cursor"), "pages": data.get("pages", 1)},
                  json_output, _format_post_list(results, full=bool(opts.get("full"))))
            return

        if endpoint in ("reposts", "quotes"):
            target = need_target()
            func = fx_api.status_reposts if endpoint == "reposts" else fx_api.status_quotes
            data = func(target, pages=pages, count=count, cursor=opts.get("cursor"))
            results = data.get("results") if isinstance(data.get("results"), list) else []
            _emit({"code": 200, "endpoint": endpoint, "results": results,
                   "cursor": data.get("cursor"), "pages": data.get("pages", 1)},
                  json_output, _format_post_list(results, full=bool(opts.get("full"))))
            return

        if endpoint == "trends":
            data = fx_api.trends(count=_int_opt(opts, "count", 20, 1, 50, json_output))
            trends_list = data.get("trends") if isinstance(data.get("trends"), list) else []
            lines = []
            for i, trend in enumerate(trends_list, 1):
                if isinstance(trend, dict):
                    lines.append(f"{i}. {trend.get('name')} — {trend.get('context') or ''}")
            _emit({"code": 200, "endpoint": "trends", "trends": trends_list, "data": data},
                  json_output, "\n".join(lines) or "(no trends)")
            return

        if endpoint == "search":
            if not rest:
                _usage("'x search' needs a query", json_output)
            query = " ".join(rest)
            feed = str(opts.get("feed") or "latest")
            handles = None
            if opts.get("from"):
                handles = [h.strip() for h in str(opts["from"]).split(",") if h.strip()]
            data = fx_api.search(query, feed=feed, count=count, pages=pages, handles=handles)
            results = data.get("results") if isinstance(data.get("results"), list) else []
            banner = f"[source: {data.get('source', 'fxtwitter')}]"
            if data.get("errors"):
                banner += " " + json.dumps(data["errors"], ensure_ascii=False)
            if data.get("hint") and not results:
                banner += "\n" + str(data["hint"])
            text = banner + "\n" + _format_post_list(
                results, "(no results)", full=bool(opts.get("full"))
            )
            _emit({"code": 200, "endpoint": "search", "source": data.get("source", "fxtwitter"),
                   "query": query, "results": results, "cursor": data.get("cursor"),
                   "reason": data.get("reason"), "errors": data.get("errors"),
                   "hint": data.get("hint"), "read_per_handle": data.get("read_per_handle")},
                  json_output, text)
            return

        if endpoint == "typeahead":
            if not rest:
                _usage("'x typeahead' needs a query", json_output)
            data = fx_api.typeahead(" ".join(rest))
            _emit({"code": 200, "endpoint": "typeahead", "data": data}, json_output,
                  json.dumps(data, ensure_ascii=False, indent=2))
            return

        _usage(f"Unknown x endpoint: {endpoint}. Run 'x-agent-reader x --help'", json_output)
    except fx_api.FxSearchUnavailable as exc:
        _emit({"ok": False, "error": str(exc), "error_type": "FxSearchUnavailable", "status": exc.status},
              json_output, f"❌ {exc}\n   Try: x-agent-reader x search <query>  (web-search fallback)")
        raise SystemExit(1)
    except fx_api.FxNotFound as exc:
        _emit({"ok": False, "error": str(exc), "error_type": "FxNotFound", "status": 404},
              json_output, f"❌ {exc}")
        raise SystemExit(1)
    except (fx_api.FxApiError, ValueError) as exc:
        _emit({"ok": False, "error": str(exc), "error_type": type(exc).__name__,
               "status": getattr(exc, "status", None)}, json_output, f"❌ {exc}")
        raise SystemExit(1)


def _handle_proxy(args: List[str], json_output: bool) -> None:
    opts, pos = _parse_opts(args, json_output)
    if opts.get("help") or not pos:
        print(PROXY_HELP)
        return
    action = pos[0].lower()
    pool = proxy_pool.get_pool()
    try:
        if action == "status":
            data = pool.status()
            lines = [
                f"mode={data['mode']} · count={data['count']} · eligible={data['eligible']} · cooling_down={data['cooling_down']}",
                f"cache={data['cache']}",
                f"protocols={data['protocols']} · socks_supported={data['socks_supported']} · stale={data['stale']}",
            ]
            _emit({"ok": True, **data}, json_output, "\n".join(lines))
            return

        if action == "refresh":
            started = time.time()
            n = pool.refresh(timeout=float(opts.get("timeout") or 60))
            data = {"ok": True, "refreshed": n, "seconds": round(time.time() - started, 1),
                    "cache": str(pool.cache_file), **pool.status()}
            _emit(data, json_output, f"✅ refreshed {n} proxies in {data['seconds']}s → {pool.cache_file}")
            return

        if action == "test":
            want = _int_opt(opts, "count", 4, 1, 50, json_output)
            timeout = float(opts.get("timeout") or 8)
            if not pool.load(refresh_if_empty=True, refresh_if_stale=True):
                _usage("proxy pool is empty; run 'x-agent-reader proxy refresh'", json_output)
            candidates = pool.pick(limit=want)
            headers = {"User-Agent": fx_api.user_agent(), "Accept": "application/json"}
            results = []
            with ThreadPoolExecutor(max_workers=max(1, len(candidates))) as ex:
                futures = {ex.submit(pool.probe, purl, headers=headers, timeout=timeout): purl
                           for purl in candidates}
                for fut in as_completed(futures):
                    results.append(fut.result())
            for item in results:
                if item.get("ok"):
                    pool.report_success(item["proxy"])
                else:
                    pool.report_failure(item["proxy"])
            ok_count = sum(1 for r in results if r.get("ok"))
            lines = [f"{'OK ' if r.get('ok') else 'BAD'} {r.get('proxy')} status={r.get('status')} {r.get('ms')}ms"
                     for r in results]
            _emit({"ok": True, "tested": len(results), "alive": ok_count, "results": results},
                  json_output, "\n".join(lines) or "(no candidates)")
            return

        _usage(f"Unknown proxy action: {action}. Run 'x-agent-reader proxy --help'", json_output)
    except Exception as exc:  # noqa: BLE001 - CLI reports the failure as JSON/text
        _emit({"ok": False, "error": str(exc), "error_type": type(exc).__name__},
              json_output, f"❌ {exc}")
        raise SystemExit(1)


def handle_x_command(args: List[str], json_output: bool = False) -> None:
    _handle_x(args, json_output)


def handle_proxy_command(args: List[str], json_output: bool = False) -> None:
    _handle_proxy(args, json_output)
