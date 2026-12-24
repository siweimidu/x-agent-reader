import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from x_agent_reader.fetchers import proxy_pool


class NormalizeEntryTests(unittest.TestCase):
    def test_proxifly_row(self):
        row = {
            "proxy": "socks5://1.2.3.4:1080",
            "protocol": "socks5",
            "ip": "1.2.3.4",
            "port": 1080,
            "anonymity": "elite",
            "score": 1,
            "geolocation": {"country": "US", "city": "X"},
        }
        entry = proxy_pool.normalize_entry(row)
        self.assertEqual(entry["proxy"], "socks5://1.2.3.4:1080")
        self.assertEqual(entry["protocol"], "socks5")
        self.assertEqual(entry["country"], "US")
        self.assertEqual(entry["port"], 1080)

    def test_live_http_row_without_proxy_field(self):
        entry = proxy_pool.normalize_entry(
            {"ip": "115.239.234.43", "port": 7302, "anonymity": "transparent", "ok": True, "ms": 63}
        )
        self.assertEqual(entry["proxy"], "http://115.239.234.43:7302")
        self.assertEqual(entry["protocol"], "http")

    def test_rejects_dead_and_garbage(self):
        self.assertIsNone(proxy_pool.normalize_entry({"ip": "1.1.1.1", "port": 80, "ok": False}))
        self.assertIsNone(proxy_pool.normalize_entry({"ip": "1.1.1.1"}))
        self.assertIsNone(proxy_pool.normalize_entry("not a dict"))
        self.assertIsNone(proxy_pool.normalize_entry({"proxy": "ftp://1.1.1.1:21", "protocol": "ftp"}))


class ProxyPoolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.list_file = Path(self.tmp.name) / "proxies.json"
        self.cache_file = Path(self.tmp.name) / "cache.json"
        self.list_file.write_text(
            json.dumps(
                [
                    {"proxy": "http://10.0.0.1:8080", "protocol": "http"},
                    {"proxy": "http://10.0.0.2:8080", "protocol": "http"},
                    {"proxy": "http://10.0.0.3:8080", "protocol": "http"},
                ]
            ),
            encoding="utf-8",
        )
        self.pool = proxy_pool.ProxyPool(
            cache_file=str(self.cache_file), list_file=str(self.list_file)
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_load_and_round_robin_pick(self):
        self.assertEqual(len(self.pool.load()), 3)
        first = self.pool.pick_one()
        second = self.pool.pick_one(exclude={first})
        self.assertNotEqual(first, second)
        three = self.pool.pick(limit=3)
        self.assertEqual(len(three), 3)
        self.assertEqual(len(set(three)), 3)

    def test_failure_cooldown_skips_proxy(self):
        self.pool.load()
        bad = self.pool.pick_one()
        self.pool.report_failure(bad, ttl=60)
        picked = {self.pool.pick_one() for _ in range(10)}
        self.assertNotIn(bad, picked)
        self.pool.report_success(bad)
        self.assertIn(bad, {self.pool.pick_one() for _ in range(10)})

    def test_status_counts(self):
        status = self.pool.status()
        self.assertEqual(status["mode"], "auto")
        self.assertEqual(status["count"], 3)
        self.assertEqual(status["eligible"], 3)
        self.assertEqual(status["protocols"]["http"], 3)

    def test_env_proxies_reads_https_proxy(self):
        with mock.patch.dict(
            os.environ,
            {"HTTPS_PROXY": "http://127.0.0.1:7897", "HTTP_PROXY": ""},
            clear=False,
        ):
            self.assertEqual(
                proxy_pool.env_proxies(),
                {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"},
            )

    def test_mode_falls_back_to_auto(self):
        with mock.patch.dict(os.environ, {"X_AGENT_READER_PROXY_MODE": "bogus"}):
            self.assertEqual(proxy_pool.mode(), "auto")
        with mock.patch.dict(os.environ, {"X_AGENT_READER_PROXY_MODE": "always"}):
            self.assertEqual(proxy_pool.mode(), "always")


if __name__ == "__main__":
    unittest.main()
