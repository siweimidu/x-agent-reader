# Changelog

## [2.2.2] - 2026-12-24

**Search is strictly keyless.**

### Removed

- The optional BYO-key Web Search API path (`_api_search_ids`, `BRAVE_API_KEY` /
  `EXA_API_KEY` / `TAVILY_API_KEY`, `source = "web_search_api"`). `x search` reads no API
  key from the environment; docs, env tables and the Agent Skill no longer mention any.

### Changed

- Keyless HTML fallback hardened: browser User-Agent for search engines (the fxtwitter UA
  gets blocked), DuckDuckGo HTML + DuckDuckGo Lite + Bing + Bing RSS engines, `kl=us-en`
  and `cc=US&setlang=en-US` region params, Bing `ck/a?...&u=a1<base64url>` redirect
  decoding, and Bing `›` breadcrumb cites (`x.com › user › status › 123`) parsed as IDs.
- Version 2.2.2.

## [2.2.1] - 2026-12-24

**Zero-key search, stated plainly.**

`x search` needs no API key. Docs, CLI help and the Agent Skill now present the keyless
chain first — fxtwitter `/2/search` → DuckDuckGo / Bing HTML engines → `--from <handles>`
timeline keyword filter.

### Changed

- README (zh/en), `docs/USAGE.md`, `docs/FX_API_V2.md`, `docs/SUPERSET.md`: search chain
  reordered to keyless-first; measured record updated (zero-key `--from openai` → 25 posts,
  `source=timeline_filter`).
- `x-agent-reader --help` / `x-agent-reader x --help`: fallback wording names only the
  keyless chain.
- Version 2.2.1.

## [2.2.0] - 2026-12-24

**Search X posts — `x-agent-reader x search` (fxtwitter API v2 + search fallback + proxifly proxy pool).**

### Added

- `x-agent-reader x search <query> [--count N] [--pages N] [--feed latest|top|media] [--from handle1,handle2] [--full] [--json]`
  — keyword-search X posts; each hit comes back with full text, author, timestamp and
  stats (views / likes / bookmarks / replies / reposts / quotes). `--full` prints the
  complete post text instead of a 140-char snippet.
- Search fallback chain while upstream `/2/search` answers 503:
  zero API key by default — `/2/search` → DuckDuckGo / Bing HTML engines → `--from <handles>`
  keyword filter over `/2/profile/{handle}/statuses` (`timeline_filter`). Every hit is
  hydrated through `/2/status/{id}`; the JSON `source` field names the layer that answered.
- fxtwitter API v2 client (`x_agent_reader/fetchers/fx_api.py`, `x_agent_reader/fx_cli.py`):
  all 16 routes as `x-agent-reader x search|status|thread|conversation|profile|statuses|articles|media|followers|following|reposts|quotes|trends|typeahead|...`,
  with a custom User-Agent (browser UAs are blocked), X Article rendering from Draft.js
  blocks and quoted Articles, and `extra.stats`.
- proxifly free proxy pool (`x_agent_reader/fetchers/proxy_pool.py`): automatic rotation on
  403 / 429 / 451 / 5xx; `x-agent-reader proxy status|refresh|test`.
- MCP tools `x_search(query)`, `x_post(post)`, `x_profile(handle)`, `x_trends()`;
  Python `fx_api.search()`, `fx_api.search_in_timeline()`.
- `docs/FX_API_V2.md`; tests `tests/test_fx_api.py`, `tests/test_proxy_pool.py`.

### Changed

- Main README, English README, plugin descriptions and the main Agent Skill now lead with
  X post search — search first, read second.
- Version 2.2.0.

## [2.1.0] - 2026-12-16

**Post analytics — engagement stats and reply leaderboards for X posts.**

### Added

- `x-agent-reader analyze <x-status-url|post-id> [--json] [--top N] [--direct-network]`
  — engagement stats (thread likes, reply counts, reply depth) + reply leaderboards
  (by likes / by reply count / top reply authors).
- `x_agent_reader/analytics.py` — `analyze_thread()` + `format_analysis()`.
- MCP tool `analyze_x_thread(url)`; Python `UniversalReader.analyze_x_thread(url)`.
- `x_thread.to_json()` replies now keep `favorite_count` (was dropped by fav=False).
- `tests/test_analytics.py`.

### Changed

- Version 2.1.0.

## [2.0.0] - 2026-12-15

**x-agent-reader 2.0.0 — x-reader 的超集。**

Built on the complete **x-reader v0.5.2** source (MIT) and adds the **x-post-fetch**
X full-thread engine on top.

### Added (superset deltas over x-reader)

- `x-agent-reader thread <x-status-url|post-id> [--json] [--media] [--direct-network]`
  — X full-thread deep read: whole author thread (up to root, down the self-reply
  chain), replies by others, quoted posts, note text, X Article text, favorite counts.
- `x_agent_reader/fetchers/x_thread.py` — vendored x-post-fetch x_thread engine;
  `x_agent_reader/fetchers/x_thread_bridge.py` — bridge to a `from_twitter()` payload.
- Evidence Receipt: `components.thread = PASS` for a complete thread read;
  `thread_continuation_partial` for an incomplete one; new `thread_status`,
  `thread_posts`, `thread_ancestors`, `thread_replies`, `thread_quoted`,
  `thread_root_id`, `thread_diagnostics` fields.
- `fetch_method: x_thread` added to the verified X fetch methods.
- MCP tool `read_x_thread(url)`.
- Python API: `UniversalReader.read_thread(url)`.
- `tests/test_x_thread_integration.py` — 8 tests covering the bridge/evidence contract.

### Kept (all of x-reader v0.5.2)

- Nine source types (X, web, YouTube, Bilibili, podcast, WeChat, Xiaohongshu,
  Telegram, RSS), Evidence Receipt four-state contract, CLI, MCP server, web app,
  doctor, four Agent Skills (x-reader / link-reader / video / analyzer), audio
  preview/transcription, URL validation, hosted hardening, usage metrics.

### Changed

- Package renamed `x_reader` -> `x_agent_reader`; console scripts now
  `x-agent-reader`, `x-agent-reader-mcp`, `x-agent-reader-web`
  (old `x-reader` names kept as aliases).
- Version 2.0.0.
