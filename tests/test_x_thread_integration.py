# -*- coding: utf-8 -*-
"""x-agent-reader superset: the x-post-fetch x_thread engine wired into the reader."""

import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from x_agent_reader.evidence import classify_payload  # noqa: E402
from x_agent_reader.schema import from_twitter  # noqa: E402


def thread_payload(**overrides):
    data = dict(
        text="[x-thread] @alice / 2 posts / root=100 / start=100\n\n1. 100 ...\nhello\n\n2. 101 ...\nworld",
        author="@alice",
        url="https://x.com/alice/status/100",
        post_id="100",
        post_id_verified=True,
        fetch_method="x_thread",
        likes=12,
        retweets=0,
        media_status="none",
        structure_status="verified",
        quote_status="none",
        poll_status="none",
        article_status="none",
        thread_marker=True,
        thread_status="read",
        thread_posts=2,
        thread_ancestors=0,
        thread_replies=0,
        thread_quoted=0,
        thread_root_id="100",
        thread_diagnostics={"chain_ok": True, "start_included": True, "uncompleted_longform": 0},
    )
    data.update(overrides)
    return data


class XThreadBridgeTest(unittest.TestCase):
    def test_status_url_detection(self):
        from x_agent_reader.fetchers.x_thread_bridge import is_status_url

        self.assertTrue(is_status_url("https://x.com/alice/status/1234567890"))
        self.assertTrue(is_status_url("https://twitter.com/alice/status/1234567890?s=20"))
        self.assertTrue(is_status_url("1234567890"))
        self.assertFalse(is_status_url("https://example.com/hello"))

    def test_from_twitter_keeps_thread_fields(self):
        content = from_twitter(thread_payload())
        extra = content.extra
        self.assertEqual(extra["fetch_method"], "x_thread")
        self.assertEqual(extra["thread_status"], "read")
        self.assertEqual(extra["thread_posts"], 2)
        self.assertEqual(extra["thread_diagnostics"]["chain_ok"], True)

    def test_thread_read_receipt_is_pass(self):
        receipt = classify_payload(from_twitter(thread_payload()).to_dict())
        self.assertEqual(receipt["status"], "PASS")
        self.assertEqual(receipt["components"].get("thread"), "PASS")

    def test_partial_thread_receipt_is_partial(self):
        receipt = classify_payload(from_twitter(thread_payload(thread_status="partial")).to_dict())
        self.assertEqual(receipt["status"], "PARTIAL")
        self.assertEqual(receipt["components"].get("thread"), "PARTIAL")

    def test_legacy_thread_marker_behaviour_is_unchanged(self):
        data = thread_payload()
        data.pop("thread_status")
        receipt = classify_payload(from_twitter(data).to_dict())
        self.assertEqual(receipt["components"].get("thread"), "PARTIAL")

    def test_bridge_maps_a_thread_object(self):
        from x_agent_reader.fetchers import x_thread_bridge

        class _P(dict):
            pass

        thread = type("T", (), {})()
        thread.start_id = "100"
        thread.posts = [{"id": "100", "author": "alice", "text": "hello", "is_article": False}]
        thread.ancestors = []
        thread.replies = []
        thread.quoted = []
        thread.media_notes = []
        thread.uncompleted_longform = 0
        thread.start_page_ok = True
        thread.excluded = 0

        with patch.object(x_thread_bridge.x_thread, "build", return_value=thread), \
             patch.object(x_thread_bridge.x_thread, "to_json", return_value={
                 "author": "alice", "posts": [{"id": "100", "text": "hello", "favorite_count": 7}],
                 "ancestors": [], "replies": [], "quoted": [],
                 "diagnostics": {"chain_ok": True, "start_included": True, "uncompleted_longform": 0},
                 "root_id": "100",
             }), \
             patch.object(x_thread_bridge.x_thread, "render", return_value="digest"):
            data = x_thread_bridge.read_thread_sync("https://x.com/alice/status/100")

        self.assertEqual(data["fetch_method"], "x_thread")
        self.assertEqual(data["thread_status"], "read")
        self.assertEqual(data["likes"], 7)
        self.assertTrue(data["post_id_verified"])

    def test_cli_thread_command_exists_in_help(self):
        import os
        import subprocess

        out = subprocess.run(
            [sys.executable, "-m", "x_agent_reader.cli", "--help"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            cwd=str(ROOT), timeout=60,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("thread", out.stdout)

    def test_reader_has_read_thread(self):
        from x_agent_reader.reader import UniversalReader

        self.assertTrue(hasattr(UniversalReader, "read_thread"))


if __name__ == "__main__":
    unittest.main()
