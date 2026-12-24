import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

from x_agent_reader import fx_cli
from x_agent_reader.fetchers import fx_api


TWEET = {
    "id": "20",
    "url": "https://x.com/jack/status/20",
    "text": "just setting up my twttr",
    "author": {"screen_name": "jack", "name": "jack", "id": "12"},
    "created_at": "Tue Mar 21 20:50:14 +0000 2006",
    "created_timestamp": 1142974214,
    "views": 100,
    "likes": 10,
    "bookmarks": 3,
    "replies": 2,
    "reposts": 1,
    "quotes": 0,
}


def _run(func, args):
    args = [a for a in args if a != "--json"]  # main() strips --json before dispatching
    buf = io.StringIO()
    with redirect_stdout(buf):
        func(args, json_output=True)
    return json.loads(buf.getvalue())


class FxCliTests(unittest.TestCase):
    def test_status_json_shape(self):
        with mock.patch.object(fx_api, "status", return_value={"status": TWEET}) as st:
            out = _run(fx_cli.handle_x_command, ["status", "20", "--json"])
        st.assert_called_once()
        self.assertTrue(out["ok"])
        self.assertEqual(out["endpoint"], "status")
        self.assertEqual(out["post"]["id"], "20")
        self.assertEqual(out["post"]["author_id"], "12")
        self.assertEqual(out["post"]["stats"]["bookmarks"], 3)

    def test_status_not_found_is_structured_error(self):
        with mock.patch.object(fx_api, "status", side_effect=fx_api.FxNotFound("gone", status=404)):
            with self.assertRaises(SystemExit) as ctx:
                _run(fx_cli.handle_x_command, ["status", "20", "--json"])
        self.assertEqual(ctx.exception.code, 1)

    def test_search_passes_from_handles(self):
        payload = {"code": 200, "source": "timeline_filter", "results": [], "errors": {}}
        with mock.patch.object(fx_api, "search", return_value=payload) as search:
            out = _run(fx_cli.handle_x_command, ["search", "openai", "--from", "id:12,jack", "--pages", "2", "--json"])
        self.assertEqual(search.call_args.kwargs["handles"], ["id:12", "jack"])
        self.assertEqual(search.call_args.kwargs["pages"], 2)
        self.assertEqual(out["source"], "timeline_filter")

    def test_search_full_prints_complete_post_text(self):
        long_text = "A" * 300 + "ENDMARK"
        payload = {
            "code": 200,
            "source": "web_search_fallback",
            "results": [
                {
                    "id": "1",
                    "text": long_text,
                    "author": {"screen_name": "a"},
                    "url": "https://x.com/a/status/1",
                    "likes": 1,
                }
            ],
        }
        buf = io.StringIO()
        with mock.patch.object(fx_api, "search", return_value=payload):
            with redirect_stdout(buf):
                fx_cli.handle_x_command(["search", "q", "--full"], json_output=False)
        self.assertIn("ENDMARK", buf.getvalue())
        buf2 = io.StringIO()
        with mock.patch.object(fx_api, "search", return_value=payload):
            with redirect_stdout(buf2):
                fx_cli.handle_x_command(["search", "q"], json_output=False)
        self.assertNotIn("ENDMARK", buf2.getvalue())

    def test_pages_out_of_range_is_usage_error(self):
        with self.assertRaises(SystemExit) as ctx:
            _run(fx_cli.handle_x_command, ["statuses", "jack", "--pages", "0", "--json"])
        self.assertEqual(ctx.exception.code, 1)

    def test_proxy_status_json(self):
        fake_pool = mock.Mock()
        fake_pool.status.return_value = {
            "mode": "auto", "cache": "x", "list_file": None, "count": 10,
            "eligible": 8, "cooling_down": 2, "protocols": {"http": 10},
            "socks_supported": True, "fetched_at": 1.0, "stale": False, "refresh_hours": 6.0,
        }
        with mock.patch.object(fx_cli.proxy_pool, "get_pool", return_value=fake_pool):
            out = _run(fx_cli.handle_proxy_command, ["status", "--json"])
        self.assertTrue(out["ok"])
        self.assertEqual(out["eligible"], 8)
        self.assertEqual(out["cooling_down"], 2)


if __name__ == "__main__":
    unittest.main()
