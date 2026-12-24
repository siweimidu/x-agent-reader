import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from x_agent_reader.fetchers import fx_api, proxy_pool


class FakeResp:
    def __init__(self, status_code=200, payload=None, text=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload or {})

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


def _tweet(**over):
    base = {
        "type": "status",
        "id": "20",
        "url": "https://x.com/jack/status/20",
        "text": "hello world",
        "author": {"screen_name": "jack", "name": "jack"},
        "created_at": "Tue Mar 21 20:50:14 +0000 2006",
        "created_timestamp": 1142974214,
        "views": 100,
        "likes": 10,
        "bookmarks": 3,
        "replies": 2,
        "reposts": 1,
        "quotes": 0,
        "lang": "en",
    }
    base.update(over)
    return base


def _article():
    return {
        "id": "999",
        "title": "open the frontier",
        "content": {
            "blocks": [
                {"type": "header-two", "text": "Section A", "entityRanges": []},
                {
                    "type": "unstyled",
                    "text": "read the docs",
                    "entityRanges": [{"key": 0, "offset": 9, "length": 4}],
                },
                {"type": "unstyled", "text": "second paragraph", "entityRanges": []},
            ],
            "entityMap": [
                {"key": "7", "value": {"type": "LINK", "data": {"url": "https://example.com/docs"}}}
            ],
        },
    }


class UserAgentTests(unittest.TestCase):
    def test_default_is_custom_not_browser(self):
        with mock.patch.dict(os.environ, {"X_AGENT_READER_FX_UA": ""}):
            ua = fx_api.user_agent()
        self.assertEqual(ua, fx_api.DEFAULT_UA)
        self.assertNotIn("Mozilla", ua)

    def test_custom_ua_env_is_kept(self):
        with mock.patch.dict(os.environ, {"X_AGENT_READER_FX_UA": "MyBot/1.0"}):
            self.assertEqual(fx_api.user_agent(), "MyBot/1.0")

    def test_browser_ua_env_is_replaced(self):
        with mock.patch.dict(os.environ, {"X_AGENT_READER_FX_UA": "Mozilla/5.0 (Windows NT 10.0)"}):
            self.assertEqual(fx_api.user_agent(), fx_api.DEFAULT_UA)


class IdHandleTests(unittest.TestCase):
    def test_clean_id(self):
        self.assertEqual(fx_api._clean_id("20"), "20")
        self.assertEqual(fx_api._clean_id("https://x.com/jack/status/20?s=20"), "20")
        self.assertEqual(fx_api._clean_id("https://twitter.com/a/statuses/123456"), "123456")
        with self.assertRaises(ValueError):
            fx_api._clean_id("not-a-post")

    def test_clean_handle(self):
        self.assertEqual(fx_api._clean_handle("jack"), "jack")
        self.assertEqual(fx_api._clean_handle("@jack"), "jack")
        self.assertEqual(fx_api._clean_handle("id:12"), "id:12")
        self.assertEqual(fx_api._clean_handle("https://x.com/jack"), "jack")
        with self.assertRaises(ValueError):
            fx_api._clean_handle("not a handle")
        with self.assertRaises(ValueError):
            fx_api._clean_handle("https://x.com/home")


class ArticleRenderTests(unittest.TestCase):
    def test_render_article_blocks_and_links(self):
        text = fx_api.render_article(_article())
        self.assertTrue(text.startswith("open the frontier\n\n## Section A"))
        self.assertIn("read the docs", text)
        self.assertIn("https://example.com/docs", text)
        self.assertIn("second paragraph", text)
        self.assertLess(text.index("Section A"), text.index("second paragraph"))

    def test_full_text_appends_article_body(self):
        tweet = _tweet(article=_article())
        text = fx_api.full_text(tweet)
        self.assertIn("hello world", text)
        self.assertIn("second paragraph", text)

    def test_full_text_quoted_article(self):
        tweet = _tweet(quote=_tweet(id="21", text="quoted lead", article=_article()))
        text = fx_api.full_text(tweet, include_quoted=True)
        self.assertIn("[Quoted post by @jack]", text)
        self.assertIn("second paragraph", text)

    def test_shape_status_exposes_stats_and_article(self):
        tweet = _tweet(article=_article())
        shaped = fx_api.shape_status(tweet)
        self.assertEqual(shaped["id"], "20")
        self.assertEqual(shaped["author"], "jack")
        self.assertEqual(shaped["author_id"], "")
        self.assertEqual(shaped["stats"]["bookmarks"], 3)
        self.assertEqual(shaped["article"]["title"], "open the frontier")
        self.assertGreater(shaped["article"]["chars"], 0)
        self.assertIn("second paragraph", shaped["text"])


class EndpointContractTests(unittest.TestCase):
    def setUp(self):
        fx_api.reset_rate_budget()

    def test_status_path_and_params(self):
        with mock.patch.object(fx_api, "_get_json", return_value={"status": _tweet()}) as gj:
            fx_api.status("https://x.com/jack/status/20", about_account=True)
        gj.assert_called_once()
        path, params = gj.call_args.args
        self.assertEqual(path, "/2/status/20")
        self.assertEqual(params["about_account"], "true")

    def test_profile_subroutes(self):
        with mock.patch.object(fx_api, "_get_json", return_value={"results": []}) as gj:
            fx_api.profile_statuses("jack", since=1700000000, count=5)
            fx_api.profile_articles("id:12", count=5)
            fx_api.profile_media("jack", count=5)
            fx_api.profile_followers("jack", count=5)
            fx_api.profile_following("jack", count=5)
            fx_api.profile("id:12", about=True)
        paths = [c.args[0] for c in gj.call_args_list]
        self.assertEqual(
            paths,
            [
                "/2/profile/jack/statuses",
                "/2/profile/id:12/articles",
                "/2/profile/jack/media",
                "/2/profile/jack/followers",
                "/2/profile/jack/following",
                "/2/profile/id:12/about",
            ],
        )
        self.assertEqual(gj.call_args_list[0].args[1]["since"], 1700000000)

    def test_conversation_ranking_and_cursor_pagination(self):
        pages = [
            {"status": _tweet(), "thread": [], "replies": [{"id": "1"}], "cursor": {"bottom": "c1"}},
            {"status": _tweet(), "thread": [], "replies": [{"id": "2"}], "cursor": {"bottom": None}},
        ]
        with mock.patch.object(fx_api, "_get_json", side_effect=pages) as gj:
            out = fx_api.conversation("20", ranking="recency", pages=2)
        self.assertEqual([r["id"] for r in out["replies"]], ["1", "2"])
        self.assertEqual(gj.call_args_list[0].args[1]["ranking_mode"], "recency")
        self.assertEqual(gj.call_args_list[1].args[1]["cursor"], "c1")

    def test_trends_only_accepts_trending(self):
        with self.assertRaises(ValueError):
            fx_api.trends(kind="news")
        with mock.patch.object(fx_api, "_get_json", return_value={"trends": []}) as gj:
            fx_api.trends(count=5)
        self.assertEqual(gj.call_args.args[0], "/2/trends")
        self.assertEqual(gj.call_args.args[1], {"type": "trending", "count": 5})

    def test_status_reposts_and_quotes_paths(self):
        with mock.patch.object(fx_api, "_get_json", return_value={"results": []}) as gj:
            fx_api.status_reposts("20", count=5)
            fx_api.status_quotes("20", count=5)
        self.assertEqual(gj.call_args_list[0].args[0], "/2/status/20/reposts")
        self.assertEqual(gj.call_args_list[1].args[0], "/2/status/20/quotes")


class RotationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.list_file = Path(self.tmp.name) / "proxies.json"
        self.list_file.write_text(
            json.dumps(
                [
                    {"proxy": "http://10.0.0.1:8080", "protocol": "http"},
                    {"proxy": "http://10.0.0.2:8080", "protocol": "http"},
                ]
            ),
            encoding="utf-8",
        )
        self.cache_file = Path(self.tmp.name) / "proxifly-cache.json"
        self.env = {
            "X_AGENT_READER_PROXY_MODE": "auto",
            "X_AGENT_READER_PROXY_LIST": str(self.list_file),
            "X_AGENT_READER_PROXY_CACHE": str(self.cache_file),
            "X_AGENT_READER_PROXY_MAX_TRIES": "2",
            "HTTPS_PROXY": "",
            "https_proxy": "",
            "HTTP_PROXY": "",
            "http_proxy": "",
            "ALL_PROXY": "",
            "all_proxy": "",
            "X_AGENT_READER_FX_UA": "",
        }
        self.patcher = mock.patch.dict(os.environ, self.env, clear=False)
        self.patcher.start()
        proxy_pool.reset_pool()
        fx_api.reset_rate_budget()

    def tearDown(self):
        self.patcher.stop()
        proxy_pool.reset_pool()
        self.tmp.cleanup()

    def test_429_rotates_to_pool_and_sends_custom_ua(self):
        calls = []

        def fake_get(url, params=None, headers=None, timeout=None, proxies=None):
            calls.append({"url": url, "headers": headers, "proxies": proxies})
            if len(calls) == 1:
                return FakeResp(429, {"code": 429, "message": "rate limited"})
            return FakeResp(200, {"status": _tweet()})

        with mock.patch("x_agent_reader.fetchers.proxy_pool.requests.get", side_effect=fake_get) as pget:
            payload = fx_api.status("20")
        self.assertEqual(payload["status"]["id"], "20")
        self.assertEqual(len(pget.call_args_list), 2)
        first, second = pget.call_args_list
        self.assertIsNone(first.kwargs["proxies"])
        self.assertEqual(
            second.kwargs["proxies"],
            {"http": "http://10.0.0.1:8080", "https": "http://10.0.0.1:8080"},
        )
        self.assertEqual(
            first.kwargs["headers"]["User-Agent"], fx_api.DEFAULT_UA
        )
        self.assertNotIn("Mozilla", first.kwargs["headers"]["User-Agent"])

    def test_404_is_not_retried(self):
        with mock.patch(
            "x_agent_reader.fetchers.proxy_pool.requests.get",
            return_value=FakeResp(404, {"code": 404, "message": "User not found"}),
        ) as pget:
            with self.assertRaises(fx_api.FxNotFound):
                fx_api.profile("nobody")
        self.assertEqual(pget.call_count, 1)

    def test_search_503_is_not_retried(self):
        resp = FakeResp(
            503,
            {"code": 503, "message": "X/Twitter search is unavailable due to current API limitations."},
        )
        with mock.patch("x_agent_reader.fetchers.proxy_pool.requests.get", return_value=resp) as pget:
            with self.assertRaises(fx_api.FxSearchUnavailable):
                fx_api.search("openai", fallback=False)
        self.assertEqual(pget.call_count, 1)

    def test_all_transports_fail_raises_last_error(self):
        with mock.patch(
            "x_agent_reader.fetchers.proxy_pool.requests.get",
            return_value=FakeResp(503, {"code": 503, "message": "upstream"}),
        ) as pget:
            with self.assertRaises(fx_api.FxApiError):
                fx_api.status("20")
        # 1 default + 2 pool tries
        self.assertEqual(pget.call_count, 3)


class SearchFallbackTests(unittest.TestCase):
    def setUp(self):
        fx_api.reset_rate_budget()

    def test_api_search_provider_wins_over_html(self):
        with mock.patch.object(fx_api, "_api_search_ids", return_value=["20"]) as api_ids, \
                mock.patch.object(fx_api, "_html_search") as html_search, \
                mock.patch.object(fx_api, "status", return_value={"status": _tweet(id="20")}):
            out = fx_api.search_fallback("openai", count=5)
        self.assertEqual(out["source"], "web_search_api")
        self.assertEqual([t["id"] for t in out["results"]], ["20"])
        api_ids.assert_called_once()
        self.assertEqual(api_ids.call_args.args[0], "openai site:x.com")
        html_search.assert_not_called()

    def test_brave_key_maps_urls_to_status_ids(self):
        class _Resp:
            status_code = 200

            def json(self):
                return {
                    "web": {
                        "results": [
                            {"url": "https://x.com/a/status/123"},
                            {"url": "https://x.com/b/status/456?s=20"},
                        ]
                    }
                }

        with mock.patch.dict(
            os.environ,
            {"BRAVE_API_KEY": "test-key", "BRAVE_SEARCH_API_KEY": "", "EXA_API_KEY": "", "TAVILY_API_KEY": ""},
        ):
            with mock.patch("requests.get", return_value=_Resp()) as get:
                ids = fx_api._api_search_ids("q", count=5)
        self.assertEqual(ids, ["123", "456"])
        self.assertEqual(get.call_args.kwargs["headers"]["X-Subscription-Token"], "test-key")

    def test_no_search_keys_returns_empty(self):
        with mock.patch.dict(
            os.environ,
            {"BRAVE_API_KEY": "", "BRAVE_SEARCH_API_KEY": "", "EXA_API_KEY": "", "TAVILY_API_KEY": ""},
        ):
            self.assertEqual(fx_api._api_search_ids("q"), [])

    def test_search_falls_back_to_html_then_status(self):
        with mock.patch.object(fx_api, "_paged_results", side_effect=fx_api.FxSearchUnavailable("503")), \
                mock.patch.object(fx_api, "_html_search", return_value=["20", "21"]) as html_search, \
                mock.patch.object(
                    fx_api,
                    "status",
                    side_effect=[{"status": _tweet(id="20")}, {"status": _tweet(id="21")}],
                ):
            out = fx_api.search("openai", count=5)
        self.assertEqual(out["source"], "web_search_fallback")
        self.assertEqual([t["id"] for t in out["results"]], ["20", "21"])
        html_search.assert_called_once()

    def test_extract_status_ids_handles_ddg_redirect_encoding(self):
        raw = (
            '<a href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fx.com%2Fjack%2Fstatus%2F20%3Fs%3D20">'
            "one</a> https://twitter.com/a/status/3223456789"
        )
        self.assertEqual(fx_api._extract_status_ids(raw), ["20", "3223456789"])

    def test_search_in_timeline_filters_all_terms(self):
        posts = [
            {"id": "1", "text": "OpenAI ships a new model", "created_timestamp": 10},
            {"id": "2", "text": "something else entirely", "created_timestamp": 20},
            {"id": "3", "text": "new model from openai", "created_timestamp": 30},
        ]
        with mock.patch.object(
            fx_api, "profile_statuses", return_value={"results": posts, "cursor": {"bottom": None}}
        ):
            out = fx_api.search_in_timeline(["jack"], "openai model", pages=1, count=10)
        self.assertEqual(out["source"], "timeline_filter")
        self.assertEqual([t["id"] for t in out["results"]], ["3", "1"])

    def test_search_with_handles_skips_2_search(self):
        with mock.patch.object(
            fx_api, "search_in_timeline", return_value={"code": 200, "results": [], "source": "timeline_filter"}
        ) as stf, mock.patch.object(fx_api, "_paged_results") as paged:
            fx_api.search("openai", handles=["jack"])
        stf.assert_called_once()
        paged.assert_not_called()


if __name__ == "__main__":
    unittest.main()
