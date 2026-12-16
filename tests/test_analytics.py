# -*- coding: utf-8 -*-
"""x-agent-reader post analytics: engagement stats + reply leaderboards."""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from x_agent_reader.analytics import analyze_thread, format_analysis  # noqa: E402


def thread_fixture():
    return {
        "start_id": "100",
        "root_id": "100",
        "author": "alice",
        "posts": [
            {"id": "100", "author": "alice", "text": "root post", "created_at": "2026-01-01T00:00:00Z",
             "url": "https://x.com/alice/status/100", "favorite_count": 100},
            {"id": "101", "author": "alice", "text": "post 2", "created_at": "2026-01-01T00:01:00Z",
             "url": "https://x.com/alice/status/101", "favorite_count": 50},
        ],
        "ancestors": [],
        "replies": [
            {"id": "201", "author": "bob", "text": "great", "parent": "100", "favorite_count": 30,
             "created_at": "2026-01-01T01:00:00Z", "url": "https://x.com/bob/status/201"},
            {"id": "202", "author": "carol", "text": "meh", "parent": "100", "favorite_count": 5,
             "created_at": "2026-01-01T02:00:00Z", "url": "https://x.com/carol/status/202"},
            {"id": "203", "author": "dave", "text": "reply to bob", "parent": "201", "favorite_count": 7,
             "created_at": "2026-01-01T03:00:00Z", "url": "https://x.com/dave/status/203"},
            {"id": "204", "author": "bob", "text": "second", "parent": "100", "favorite_count": 1,
             "created_at": "2026-01-01T04:00:00Z", "url": "https://x.com/bob/status/204"},
        ],
        "quoted": [],
        "excluded": 0,
        "diagnostics": {"chain_ok": True, "start_included": True},
    }


class AnalyticsTest(unittest.TestCase):
    def test_stats(self):
        r = analyze_thread(thread_fixture())
        s = r["stats"]
        self.assertEqual(s["thread_posts"], 2)
        self.assertEqual(s["thread_likes_total"], 150)
        self.assertEqual(s["thread_likes_avg"], 75.0)
        self.assertEqual(s["thread_likes_max"], 100)
        self.assertEqual(s["replies_visible"], 4)
        self.assertEqual(s["reply_authors"], 3)
        self.assertEqual(s["replies_likes_total"], 43)
        self.assertEqual(s["replies_likes_max"], 30)
        self.assertEqual(s["nested_replies"], 1)
        self.assertEqual(s["reply_depth_max"], 2)

    def test_top_replies_by_likes(self):
        r = analyze_thread(thread_fixture())
        rows = r["top_replies"]
        self.assertEqual([x["id"] for x in rows], ["201", "203", "202", "204"])
        self.assertEqual([x["likes"] for x in rows], [30, 7, 5, 1])
        self.assertEqual(rows[0]["rank"], 1)
        self.assertEqual(rows[0]["replies"], 1)   # bob's comment got one reply (203)

    def test_top_replies_by_replies(self):
        r = analyze_thread(thread_fixture())
        rows = r["top_replies_by_replies"]
        self.assertEqual(rows[0]["id"], "201")
        self.assertEqual(rows[0]["replies"], 1)
        self.assertEqual(rows[0]["likes"], 30)

    def test_top_reply_authors(self):
        r = analyze_thread(thread_fixture())
        a = r["top_reply_authors"][0]
        self.assertEqual(a["author"], "bob")
        self.assertEqual(a["replies"], 2)
        self.assertEqual(a["likes"], 31)
        self.assertEqual(a["max_likes"], 30)

    def test_top_posts(self):
        r = analyze_thread(thread_fixture())
        self.assertEqual([p["id"] for p in r["top_posts"]], ["100", "101"])

    def test_accepts_wrapped_payload_and_missing_likes(self):
        f = thread_fixture()
        f["replies"][0].pop("favorite_count")
        r = analyze_thread({"thread_json": f})
        self.assertEqual(r["top_replies"][0]["likes"], 7)  # 201 now missing -> 0; 203 7 is top
        self.assertEqual(r["stats"]["replies_likes_total"], 13)

    def test_top_limit(self):
        r = analyze_thread(thread_fixture(), top=2)
        self.assertEqual(len(r["top_replies"]), 2)
        self.assertEqual(len(r["top_posts"]), 2)

    def test_format_analysis_text(self):
        text = format_analysis(analyze_thread(thread_fixture()))
        self.assertIn("评论点赞榜", text)
        self.assertIn("@bob", text)
        self.assertIn("总览", text)

    def test_cli_analyze_json(self):
        from x_agent_reader import cli
        from tests.test_x_thread_integration import thread_payload

        data = thread_payload(thread_json=thread_fixture())
        with patch("x_agent_reader.fetchers.x_thread_bridge.read_thread_sync", return_value=data):
            buf = io.StringIO()
            with redirect_stdout(buf):
                cli.cmd_analyze("https://x.com/alice/status/100", json_output=True, top=3)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["top_replies"][0]["author"], "bob")
        self.assertIn("receipt", out)
        self.assertEqual(out["thread_status"], "read")

    def test_reader_has_analyze_x_thread(self):
        from x_agent_reader.reader import UniversalReader
        self.assertTrue(hasattr(UniversalReader, "analyze_x_thread"))


if __name__ == "__main__":
    unittest.main()
