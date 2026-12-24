# -*- coding: utf-8 -*-
"""Free temporary proxy pool backed by proxifly/free-proxy-list.

Used by ``fx_api`` when api.fxtwitter.com throttles the local IP (HTTP 429/403
or an upstream 5xx) or when ``X_AGENT_READER_PROXY_MODE=always``.

Source (override with ``X_AGENT_READER_PROXY_LIST``):
    https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/all/data.json

Environment knobs:
    X_AGENT_READER_PROXY_MODE           auto (default) | always | off
    X_AGENT_READER_PROXY_LIST           local proxifly-format JSON file (overrides download)
    X_AGENT_READER_PROXY_CACHE          cache path (default ~/.cache/x-agent-reader/proxifly.json)
    X_AGENT_READER_PROXY_REFRESH_HOURS  default 6
    X_AGENT_READER_PROXY_COOLDOWN       seconds a failed proxy is skipped (default 120)
    X_AGENT_READER_PROXY_HTTP_ONLY      "1" skips socks even when PySocks is installed
"""

from __future__ import annotations

import json
import os
import random
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import requests

PROXIFLY_ALL_URL = (
    "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/all/data.json"
)
DEFAULT_USER_AGENT = "XAgentReader/2.2 (+https://github.com/siweimidu/x-agent-reader)"
_ALLOWED_PROTOCOLS = ("http", "https", "socks4", "socks5", "socks5h")


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    try:
        return float(raw) if raw not in (None, "") else default
    except ValueError:
        return default


def mode() -> str:
    """auto = default transport first, free pool on throttle; always = pool first; off = no pool."""
    raw = (os.environ.get("X_AGENT_READER_PROXY_MODE") or "auto").strip().lower()
    return raw if raw in ("auto", "always", "off") else "auto"


def _socks_available() -> bool:
    try:
        import socks  # type: ignore  # noqa: F401
        return True
    except Exception:
        return False


def socks_enabled() -> bool:
    return _socks_available() and os.environ.get("X_AGENT_READER_PROXY_HTTP_ONLY") != "1"


def _resolve_cache_file(explicit: Optional[str] = None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("X_AGENT_READER_PROXY_CACHE")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".cache"
    return root / "x-agent-reader" / "proxifly.json"


def _resolve_list_file(explicit: Optional[str] = None) -> Optional[Path]:
    raw = explicit or os.environ.get("X_AGENT_READER_PROXY_LIST")
    return Path(raw).expanduser() if raw else None


def env_proxies() -> Optional[Dict[str, str]]:
    """Proxy map from standard env vars (Clash / system proxy), or None."""
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        value = (os.environ.get(key) or "").strip()
        if not value:
            continue
        if value.lower().startswith("socks") and not _socks_available():
            continue
        return {"http": value, "https": value}
    return None


def proxies_for(url: str) -> Dict[str, str]:
    return {"http": url, "https": url}


def normalize_entry(raw: Any) -> Optional[Dict[str, Any]]:
    """Normalize one proxifly row (or one live-http.json row) to a compact dict."""
    if not isinstance(raw, dict):
        return None
    if raw.get("ok") is False:
        return None
    url = raw.get("proxy")
    proto = str(raw.get("protocol") or "").lower().strip()
    if isinstance(url, str) and "://" in url:
        scheme = url.split("://", 1)[0].lower()
        proto = proto or scheme
    else:
        ip, port = raw.get("ip"), raw.get("port")
        if not ip or not port:
            return None
        proto = proto or "http"
        url = f"{proto}://{ip}:{port}"
    if proto not in _ALLOWED_PROTOCOLS:
        return None
    try:
        port_num = int(raw.get("port") or url.rsplit(":", 1)[-1].split("/")[0])
    except (TypeError, ValueError):
        port_num = 0
    geo = raw.get("geolocation") if isinstance(raw.get("geolocation"), dict) else {}
    try:
        score = float(raw.get("score") or 0)
    except (TypeError, ValueError):
        score = 0.0
    return {
        "proxy": url.strip(),
        "protocol": proto,
        "ip": str(raw.get("ip") or ""),
        "port": port_num,
        "anonymity": str(raw.get("anonymity") or ""),
        "score": score,
        "country": str(raw.get("country") or geo.get("country") or ""),
    }


def _dedupe(entries: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for entry in entries:
        url = entry.get("proxy")
        if not url or url in seen:
            continue
        seen.add(url)
        out.append(entry)
    return out


class ProxyPool:
    """Rotating pool of proxifly proxies with cooldown + stale cache refresh."""

    def __init__(self, cache_file: Optional[str] = None, list_file: Optional[str] = None):
        self.cache_file = _resolve_cache_file(cache_file)
        self.list_file = _resolve_list_file(list_file)
        self._lock = threading.RLock()
        self._entries: List[Dict[str, Any]] = []
        self._dead: Dict[str, float] = {}
        self._cursor = 0
        self._loaded = False
        self._fetched_at = 0.0
        self._dead_file = self.cache_file.with_name(self.cache_file.stem + ".dead.json")
        self._load_dead()

    # -- persistence ------------------------------------------------------
    def _load_dead(self) -> None:
        try:
            if self._dead_file.exists():
                raw = json.loads(self._dead_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    now = time.time()
                    self._dead = {
                        str(k): float(v) for k, v in raw.items()
                        if isinstance(v, (int, float)) and v > now
                    }
        except Exception:
            self._dead = {}

    def _save_dead(self) -> None:
        try:
            now = time.time()
            alive = {k: v for k, v in self._dead.items() if v > now}
            self._dead = alive
            if len(alive) > 20000:  # keep the sidecar bounded
                for key in list(alive)[: len(alive) - 20000]:
                    alive.pop(key, None)
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._dead_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(alive, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._dead_file)
        except Exception:
            pass

    def _parse_entries(self, raw: Any) -> List[Dict[str, Any]]:
        if isinstance(raw, dict):
            raw = raw.get("entries") or raw.get("proxies") or raw.get("results") or []
        if not isinstance(raw, list):
            return []
        return _dedupe(e for e in (normalize_entry(row) for row in raw) if e)

    def _read_entries(self) -> List[Dict[str, Any]]:
        # A local list file wins and is treated as already fresh.
        if self.list_file is not None:
            if self.list_file.exists():
                raw = json.loads(self.list_file.read_text(encoding="utf-8"))
                return self._parse_entries(raw)
            raise FileNotFoundError(f"X_AGENT_READER_PROXY_LIST not found: {self.list_file}")
        if self.cache_file.exists():
            try:
                raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._fetched_at = float(raw.get("fetched_at") or 0)
                    return self._parse_entries(raw.get("entries") or [])
                return self._parse_entries(raw)
            except Exception:
                return []
        return []

    def _is_stale(self) -> bool:
        hours = _env_float("X_AGENT_READER_PROXY_REFRESH_HOURS", 6.0)
        return (time.time() - self._fetched_at) > hours * 3600

    def refresh(self, timeout: float = 30, proxies: Optional[Dict[str, str]] = None) -> int:
        """Re-download the proxifly list and persist a compact cache. Returns entry count."""
        if self.list_file is not None:
            entries = self._read_entries()
            with self._lock:
                self._entries = entries
                self._loaded = True
                self._fetched_at = time.time()
            return len(entries)
        headers = {"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"}
        resp = requests.get(
            PROXIFLY_ALL_URL,
            headers=headers,
            timeout=timeout,
            proxies=proxies if proxies is not None else env_proxies(),
        )
        resp.raise_for_status()
        entries = self._parse_entries(resp.json())
        random.shuffle(entries)
        payload = {
            "fetched_at": time.time(),
            "source": PROXIFLY_ALL_URL,
            "count": len(entries),
            "entries": entries,
        }
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.cache_file)
        with self._lock:
            self._entries = entries
            self._loaded = True
            self._fetched_at = payload["fetched_at"]
        return len(entries)

    def load(self, *, refresh_if_empty: bool = True, refresh_if_stale: bool = False) -> List[Dict[str, Any]]:
        with self._lock:
            if self._loaded:
                entries = self._entries
            else:
                entries = self._read_entries()
                # A user-supplied list keeps its order (e.g. latency-sorted live-http.json);
                # the remote proxifly cache was already shuffled at refresh time.
                if self.list_file is None:
                    random.shuffle(entries)
                self._entries = entries
                self._loaded = True
        if refresh_if_empty and not entries:
            try:
                self.refresh()
                entries = self._entries
            except Exception:
                pass
        elif refresh_if_stale and self._is_stale() and self.list_file is None:
            try:
                self.refresh()
                entries = self._entries
            except Exception:
                pass
        return entries

    # -- selection ---------------------------------------------------------
    def _eligible(self, entry: Dict[str, Any], now: float) -> bool:
        if self._dead.get(entry["proxy"], 0) > now:
            return False
        if entry["protocol"].startswith("socks") and not socks_enabled():
            return False
        return True

    def pick(self, limit: int = 4, exclude: Iterable[str] = ()) -> List[str]:
        """Return up to ``limit`` proxy URLs, round-robin from the cursor."""
        excluded = set(exclude)
        now = time.time()
        with self._lock:
            if not self._entries:
                return []
            n = len(self._entries)
            start = self._cursor % n
            out: List[str] = []
            for i in range(n):
                entry = self._entries[(start + i) % n]
                url = entry["proxy"]
                if url in excluded or not self._eligible(entry, now):
                    continue
                out.append(url)
                if len(out) >= limit:
                    break
            if out:
                # advance past the proxy we just handed out
                first = out[0]
                for i in range(n):
                    if self._entries[(start + i) % n]["proxy"] == first:
                        self._cursor = (start + i + 1) % n
                        break
            return out

    def pick_one(self, exclude: Iterable[str] = ()) -> Optional[str]:
        got = self.pick(limit=1, exclude=exclude)
        return got[0] if got else None

    # -- health ------------------------------------------------------------
    def report_failure(self, proxy_url: str, ttl: Optional[float] = None) -> None:
        cooldown = ttl if ttl is not None else _env_float("X_AGENT_READER_PROXY_COOLDOWN", 120.0)
        with self._lock:
            self._dead[proxy_url] = time.time() + max(1.0, cooldown)
        self._save_dead()

    def report_success(self, proxy_url: str) -> None:
        with self._lock:
            self._dead.pop(proxy_url, None)

    def probe(
        self,
        proxy_url: str,
        target: str = "https://api.fxtwitter.com/2/status/20",
        timeout: float = 8.0,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        started = time.time()
        try:
            resp = requests.get(
                target,
                headers=headers or {"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"},
                proxies=proxies_for(proxy_url),
                timeout=timeout,
            )
            ok = 200 <= resp.status_code < 300
            return {
                "proxy": proxy_url,
                "ok": ok,
                "status": resp.status_code,
                "ms": int((time.time() - started) * 1000),
            }
        except Exception as exc:  # noqa: BLE001 - probe reports, never raises
            return {
                "proxy": proxy_url,
                "ok": False,
                "status": None,
                "error": f"{type(exc).__name__}: {exc}",
                "ms": int((time.time() - started) * 1000),
            }

    def status(self) -> Dict[str, Any]:
        entries = self.load(refresh_if_empty=False)
        now = time.time()
        protocols: Dict[str, int] = {}
        eligible = 0
        for entry in entries:
            protocols[entry["protocol"]] = protocols.get(entry["protocol"], 0) + 1
            if self._eligible(entry, now):
                eligible += 1
        return {
            "mode": mode(),
            "cache": str(self.cache_file),
            "list_file": str(self.list_file) if self.list_file else None,
            "count": len(entries),
            "eligible": eligible,
            "cooling_down": sum(1 for t in self._dead.values() if t > now),
            "protocols": protocols,
            "socks_supported": _socks_available(),
            "fetched_at": self._fetched_at,
            "stale": self._is_stale() if self.list_file is None else False,
            "refresh_hours": _env_float("X_AGENT_READER_PROXY_REFRESH_HOURS", 6.0),
        }


_pool_lock = threading.Lock()
_pool: Optional[ProxyPool] = None


def get_pool() -> ProxyPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = ProxyPool()
    return _pool


def reset_pool() -> None:
    """Drop the process-wide singleton (tests / env changes)."""
    global _pool
    with _pool_lock:
        _pool = None
