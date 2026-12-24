# -*- coding: utf-8 -*-
"""
x-agent-reader CLI — fetch content from any platform.

Usage:
    x-agent-reader <url>                     # Fetch a single URL
    x-agent-reader <url1> <url2> ...         # Fetch multiple URLs
    x-agent-reader <url> --json              # Full machine-readable payload and evidence receipt (UTF-8)
    x-agent-reader thread <url> [--json]     # X full-thread deep read (x-post-fetch engine)
    x-agent-reader --help                    # Show usage
    x-agent-reader doctor [--json]           # Read-only self-check: what is ready, what is missing
    x-agent-reader list                      # Show inbox contents
    x-agent-reader clear                     # Clear inbox
"""

import sys
import asyncio
import json
from pathlib import Path

try:
    import os as _os
    from dotenv import load_dotenv
    if _os.environ.get("X_AGENT_READER_HOSTED") != "1":  # hosted reads must not pick up local secrets
        load_dotenv()

    from x_agent_reader.evidence import build_receipt, failure_receipt
    from x_agent_reader.reader import UniversalReader
    from x_agent_reader.schema import UnifiedInbox, SourceType
    _IMPORT_ERROR = None
except ImportError as exc:  # keep `x-agent-reader doctor` usable on a broken install
    UniversalReader = UnifiedInbox = SourceType = None
    _IMPORT_ERROR = exc


def get_inbox_path() -> str:
    import os
    return os.getenv("INBOX_FILE", "unified_inbox.json")


def _payload_with_receipt(item, requested_url: str) -> dict:
    payload = item.to_dict()
    payload["receipt"] = build_receipt(payload, requested_url=requested_url)
    return payload


def _read_error_payload(error: Exception, requested_url: str) -> dict:
    return {
        "ok": False,
        "error": str(error),
        "error_type": type(error).__name__,
        "receipt": failure_receipt(
            requested_url, "source_fetch_failed", "x-agent-reader could not fetch the source reliably",
        ),
    }


def cmd_fetch(urls: list[str], json_output: bool = False, media_preview_seconds: int = 0,
              full_short_audio: bool = False, full_long_audio: bool = False):
    """Fetch one or more URLs.

    When json_output is True, stdout is machine-readable JSON containing the
    complete UnifiedContent payload and canonical evidence receipt instead of
    the human preview. A zero exit code only means a payload was returned;
    inspect receipt.status to determine whether the source was actually read.
    """
    import os
    async def run():
        inbox = None if os.environ.get("X_AGENT_READER_HOSTED") == "1" else UnifiedInbox(get_inbox_path())
        reader = UniversalReader(
            inbox=inbox, media_preview_seconds=media_preview_seconds,
            full_short_audio=full_short_audio, full_long_audio=full_long_audio,
        )
        if len(urls) == 1:
            item = await reader.read(urls[0])
            if json_output:
                print(json.dumps(_payload_with_receipt(item, urls[0]), ensure_ascii=False, indent=2))
            else:
                print(f"✅ [{item.source_type.value}] {item.title[:60]}")
                print(f"   {item.url}")
                print(f"   {item.content[:200]}...")
        elif json_output:
            # read_batch drops failed items, so its output cannot be zipped
            # reliably with the requested URLs (especially after redirects).
            # Keep the same concurrent reads but preserve one row per input.
            if media_preview_seconds or full_short_audio or full_long_audio:
                raise ValueError("Audio preview and full-audio modes support exactly one URL")
            results = await asyncio.gather(*(reader.read(url) for url in urls), return_exceptions=True)
            rows = []
            failed = False
            for url, result in zip(urls, results):
                if isinstance(result, Exception):
                    rows.append(_read_error_payload(result, url))
                    failed = True
                elif isinstance(result, BaseException):
                    raise result
                else:
                    rows.append(_payload_with_receipt(result, url))
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            if failed:
                sys.exit(1)
        else:
            items = await reader.read_batch(urls)
            for item in items:
                print(f"✅ [{item.source_type.value}] {item.title[:60]}")
            print(f"\n📦 Fetched {len(items)}/{len(urls)} URLs")

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        if json_output:
            print(json.dumps({"ok": False, "error": "cancelled"}, ensure_ascii=False))
        else:
            print("\n⏹ Cancelled")
        sys.exit(130)
    except Exception as e:
        if json_output:
            error = (_read_error_payload(e, urls[0]) if len(urls) == 1 else
                     {"ok": False, "error": str(e), "error_type": type(e).__name__})
            print(json.dumps(error, ensure_ascii=False))
        else:
            print(f"❌ {e}")
        sys.exit(1)


def cmd_list():
    """Show inbox contents."""
    inbox = UnifiedInbox(get_inbox_path())
    if not inbox.items:
        print("📦 Inbox is empty")
        return

    print(f"📦 Inbox: {len(inbox.items)} items\n")

    emoji_map = {
        SourceType.TELEGRAM: "📢", SourceType.RSS: "📰",
        SourceType.BILIBILI: "🎬", SourceType.PODCAST: "🎧", SourceType.XIAOHONGSHU: "📕",
        SourceType.TWITTER: "🐦", SourceType.WECHAT: "💬",
        SourceType.YOUTUBE: "▶️", SourceType.MANUAL: "✏️",
    }

    for i, item in enumerate(inbox.items[-20:], 1):
        emoji = emoji_map.get(item.source_type, "📄")
        print(f"  {i:2d}. {emoji} [{item.source_type.value:8s}] {item.title[:50]}")


def cmd_thread(url: str, json_output: bool = False, media: bool = False,
               direct_network: bool = False):
    """x-agent-reader superset: full X thread read via the x-post-fetch engine.

    Reads the whole author thread (up to the root, down the self-reply chain),
    other authors' replies, quoted posts, note text and X Article text.
    """
    from x_agent_reader.fetchers.x_thread_bridge import read_thread_sync
    from x_agent_reader.schema import from_twitter

    try:
        data = read_thread_sync(url, media=media, direct_network=direct_network)
    except Exception as e:
        if json_output:
            print(json.dumps(_read_error_payload(e, url), ensure_ascii=False))
        else:
            print(f"❌ {e}")
        sys.exit(1)
    item = from_twitter(data)
    payload = item.to_dict()
    payload["receipt"] = build_receipt(payload, requested_url=url)
    payload["thread"] = data.get("thread_json")
    if json_output:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(item.content)


def cmd_clear():
    """Clear inbox."""
    path = Path(get_inbox_path())
    if path.exists():
        confirm = input("Clear inbox? (y/N) ")
        if confirm.lower() == 'y':
            path.write_text("[]")
            print("✅ Inbox cleared")
    else:
        print("📦 Inbox is already empty")


def cmd_analyze(url: str, json_output: bool = False, top: int = 10,
                direct_network: bool = False):
    """x-agent-reader superset: engagement analytics for an X thread/post.

    Stats overview + reply leaderboards (by likes, by reply count) + top
    reply authors, computed from the x_thread payload (no extra network).
    """
    from x_agent_reader.analytics import analyze_thread, format_analysis
    from x_agent_reader.fetchers.x_thread_bridge import read_thread_sync
    from x_agent_reader.schema import from_twitter

    try:
        data = read_thread_sync(url, direct_network=direct_network)
        report = analyze_thread(data.get("thread_json") or {}, top=top)
    except Exception as e:
        if json_output:
            print(json.dumps(_read_error_payload(e, url), ensure_ascii=False))
        else:
            print(f"❌ {e}")
        sys.exit(1)

    if json_output:
        payload = from_twitter(data).to_dict()
        out = dict(report)
        out["thread_status"] = data.get("thread_status")
        out["receipt"] = build_receipt(payload, requested_url=url)
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(format_analysis(report))


def cmd_login(platform: str, headless: bool = False):
    """Open browser for manual login to a platform."""
    from x_agent_reader.login import login
    login(platform, headless=headless)


def parse_media_preview_option(args: list[str]) -> tuple[list[str], int]:
    """Only explicit --media-preview-seconds N enables bounded audio work."""
    if "--media-preview-seconds" not in args:
        return args, 0
    if args.count("--media-preview-seconds") != 1:
        raise ValueError("Specify --media-preview-seconds at most once")
    index = args.index("--media-preview-seconds")
    if index + 1 >= len(args):
        raise ValueError("Missing number after --media-preview-seconds")
    try:
        seconds = int(args[index + 1])
    except ValueError as exc:
        raise ValueError("Media preview seconds must be an integer") from exc
    if not 1 <= seconds <= 30:
        raise ValueError("Media preview must be between 1 and 30 seconds")
    return args[:index] + args[index + 2:], seconds


def main():
    # Redirected streams on Windows can default to the local ANSI code page.
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            reconfigure = getattr(stream, "reconfigure", None)
            if reconfigure is not None:
                reconfigure(encoding="utf-8", errors="backslashreplace")

    if len(sys.argv) < 2 or sys.argv[1:] in (["-h"], ["--help"], ["help"]):
        print("""
📖 x-agent-reader — Search X posts + read posts/threads and any URL

Usage:
    x-agent-reader x search "<query>" [--count N] [--pages N] [--full] [--json]
                                Search X posts (keyless: fxtwitter v2 + HTML engines / timeline filter):
                                full post text, author, stats
    x-agent-reader <url>              Fetch content from any URL
    x-agent-reader <url1> <url2>      Fetch multiple URLs
    x-agent-reader <url> --json       Print complete UnifiedContent and evidence receipt as JSON
    x-agent-reader --help            Show this help (also -h or help)
    x-agent-reader <podcast-url> --media-preview-seconds 12 --json
                                Opt-in local ASR of 1-30s; always PARTIAL
    x-agent-reader <podcast-url> --media-full-short --json
                                Opt-in whole-source ASR only if <=2 MiB / <=120s
    x-agent-reader <podcast-url> --media-full-long --json
                                Opt-in resumable whole-source <=64 MiB / <=90m
    x-agent-reader thread <x-status-url|post-id> [--json] [--media] [--direct-network]
                                X full-thread deep read: whole author thread, replies,
                                quotes, note text and X Article text (x-post-fetch engine)
    x-agent-reader analyze <x-status-url|post-id> [--json] [--top N] [--direct-network]
                                X post analytics: engagement stats, top replies by likes
                                and by reply count, top reply authors
    x-agent-reader x status <id|url> [--json]
                                fxtwitter v2 single post + full X Article text + stats
    x-agent-reader x thread <id|url> [--json]
                                fxtwitter v2 thread expansion
    x-agent-reader x profile <handle|id:ID> [--json]
                                fxtwitter v2 profile (statuses/articles/media/followers/...)
    x-agent-reader x trends|conversation|statuses|...
                                All 16 fxtwitter v2 endpoints — run 'x-agent-reader x --help'
    x-agent-reader proxy status|refresh|test [--json]
                                proxifly free-proxy pool used when the local IP is throttled
    x-agent-reader login <platform>   Login to a platform (saves session for browser fallback)
    x-agent-reader doctor [--json]    Check what is ready and what is missing (read-only)
    x-agent-reader list               Show inbox contents
    x-agent-reader clear              Clear inbox

Supported platforms:
    WeChat, Telegram, X/Twitter, YouTube,
    Bilibili, podcasts, Xiaohongshu, RSS, and any web page

Examples:
    x-agent-reader https://mp.weixin.qq.com/s/abc123
    x-agent-reader https://x.com/elonmusk/status/123456
    x-agent-reader https://www.xiaohongshu.com/explore/abc123
    x-agent-reader login xhs
""")
        return

    args = sys.argv[1:]
    json_output = "--json" in args
    args = [arg for arg in args if arg != "--json"]

    def usage_error(message: str, code: int = 2):
        # With --json, stdout stays machine-readable even for usage errors.
        if json_output:
            print(json.dumps({"ok": False, "error": message, "error_type": "UsageError"}, ensure_ascii=False))
        else:
            print(f"❌ {message}")
        sys.exit(code)

    try:
        if args.count("--media-full-short") > 1 or args.count("--media-full-long") > 1:
            raise ValueError("Specify each full-media flag at most once")
        full_short_audio = "--media-full-short" in args
        full_long_audio = "--media-full-long" in args
        args = [arg for arg in args if arg not in ("--media-full-short", "--media-full-long")]
        args, media_preview_seconds = parse_media_preview_option(args)
        if sum((full_short_audio, full_long_audio, bool(media_preview_seconds))) > 1:
            raise ValueError("Full-long, full-short and preview flags are mutually exclusive")
    except ValueError as exc:
        usage_error(str(exc))
    if not args:
        usage_error("Missing URL or command", code=1)

    cmd = args[0].lower()

    if cmd == "doctor":
        from x_agent_reader.doctor import run_doctor
        sys.exit(run_doctor(json_output=json_output))

    if _IMPORT_ERROR is not None:
        message = f"x-agent-reader is missing a dependency ({_IMPORT_ERROR}). Run `x-agent-reader doctor` to see what to fix."
        if json_output:
            print(json.dumps({"ok": False, "error": message, "error_type": "ImportError"}, ensure_ascii=False))
        else:
            print(f"❌ {message}")
        sys.exit(1)

    if cmd == "thread":
        rest = args[1:]
        media = "--media" in rest
        direct_network = "--direct-network" in rest
        rest = [arg for arg in rest if arg not in ("--media", "--direct-network")]
        if len(rest) != 1:
            usage_error(
                "Usage: x-agent-reader thread <x-status-url|post-id> [--json] [--media] [--direct-network]",
                code=1,
            )
        cmd_thread(rest[0], json_output=json_output, media=media, direct_network=direct_network)
        return

    if cmd == "x":
        from x_agent_reader.fx_cli import handle_x_command
        handle_x_command(args[1:], json_output=json_output)
        return

    if cmd == "proxy":
        from x_agent_reader.fx_cli import handle_proxy_command
        handle_proxy_command(args[1:], json_output=json_output)
        return

    if cmd == "analyze":
        rest = args[1:]
        direct_network = "--direct-network" in rest
        rest = [arg for arg in rest if arg != "--direct-network"]
        top = 10
        for i, arg in enumerate(list(rest)):
            if arg == "--top" or arg.startswith("--top="):
                if arg.startswith("--top="):
                    raw = arg.split("=", 1)[1]
                    rest = rest[:i] + rest[i + 1:]
                else:
                    if i + 1 >= len(rest):
                        usage_error("Missing number after --top", code=1)
                    raw = rest[i + 1]
                    rest = rest[:i] + rest[i + 2:]
                try:
                    top = int(raw)
                except ValueError:
                    usage_error("--top must be an integer", code=1)
                if not 1 <= top <= 100:
                    usage_error("--top must be between 1 and 100", code=1)
                break
        if len(rest) != 1:
            usage_error(
                "Usage: x-agent-reader analyze <x-status-url|post-id> [--json] [--top N] [--direct-network]",
                code=1,
            )
        cmd_analyze(rest[0], json_output=json_output, top=top, direct_network=direct_network)
        return

    if cmd == "login":
        if len(args) < 2:
            usage_error("Usage: x-agent-reader login <platform> [--headless] (supported: xhs, wechat, twitter)", code=1)
        headless = "--headless" in args
        cmd_login(args[1], headless=headless)
    elif cmd == "list":
        cmd_list()
    elif cmd == "clear":
        cmd_clear()
    elif cmd.startswith("http") or cmd.startswith("www.") or "." in cmd:
        urls = [
            arg for arg in args
            if arg.startswith(("http", "www.")) or "." in arg
        ]
        if media_preview_seconds and len(urls) != 1:
            usage_error("--media-preview-seconds accepts exactly one URL")
        if _os.environ.get("X_AGENT_READER_HOSTED") == "1":
            from x_agent_reader.utils.proc import apply_hosted_limits
            apply_hosted_limits()
        if full_long_audio:
            if len(urls) != 1:
                usage_error("--media-full-long accepts exactly one podcast URL")
            cmd_fetch(urls, json_output=json_output, full_long_audio=True)
        elif full_short_audio:
            if len(urls) != 1:
                usage_error("--media-full-short accepts exactly one podcast URL")
            cmd_fetch(urls, json_output=json_output, full_short_audio=True)
        elif media_preview_seconds:
            cmd_fetch(urls, json_output=json_output, media_preview_seconds=media_preview_seconds)
        else:
            cmd_fetch(urls, json_output=json_output)
    else:
        usage_error(f"Unknown command: {cmd}. Run 'x-agent-reader --help' for help")


if __name__ == "__main__":
    main()
