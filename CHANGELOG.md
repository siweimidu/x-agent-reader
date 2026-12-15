# Changelog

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
