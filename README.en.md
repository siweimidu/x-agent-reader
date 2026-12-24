# x-agent-reader

**Search X posts — and read them. An X/Twitter search + deep reader for AI agents, and the superset of x-reader.**

> **Not just reading posts anymore — it searches posts too.** Since 2.2.0 the built-in fxtwitter API v2 client takes a keyword, searches X, and hands back each hit with its **full text + author + timestamp + engagement stats** (views / likes / bookmarks / replies / reposts / quotes). Then follow any hit into the single post, the full X Article, the whole thread, replies, quotes, profiles and trends. No login, no API key, no browser.

Built on the complete x-reader v0.5.2 source (MIT): every x-reader capability is here
(the same nine source types, the same Evidence Receipt four-state contract, the same
CLI / MCP server / web app / four Agent Skills), plus what x-reader does not have:
**X post search (fxtwitter v2)**, the **X full-thread engine** from this repo's own
x-post-fetch, and **post analytics** (`analyze`).

Give it a URL for a post, an article, a video or a podcast; give it a keyword to find posts.

---

## ① First: search X posts — `x-agent-reader x search`

```bash
pip install "x-agent-reader @ git+https://github.com/siweimidu/x-agent-reader.git"

# keyword search over X, full text per hit (not a 140-char snippet)
x-agent-reader x search "openai" --count 10 --full

# machine-readable: results[] with full text + author + stats
x-agent-reader x search "openai" --count 20 --full --json

# keyword filter inside specific timelines (no key; works even while upstream /2/search is 503)
x-agent-reader x search "openai model" --from id:12,elonmusk --pages 3 --count 50 --full
```

Each item in `--json` `results[]`: `id` / `url` / `text` (full text) / `author` (`screen_name`, `name`, `followers`, `avatar_url`…) / `created_at` / `likes` / `replies` / `reposts` / `quotes` / `bookmarks` / `views` / `media` / `lang`.

Flags: `--count N` (1–100, default 20), `--pages N` (1–50, default 1), `--feed latest|top|media`, `--from handle1,handle2`, `--full`, `--json`.

Search chain (**zero API keys** — every default layer is a public, keyless endpoint):

| Layer | What runs | When |
|---|---|---|
| 1 | fxtwitter `/2/search` (no key) | takes over automatically once upstream recovers; currently always 503 |
| 2 | keyless DuckDuckGo / Bing HTML engines extract `x.com/<user>/status/<id>` hits, fetched via `/2/status/{id}` for full text | on `/2/search` HTTP 503. `source = "web_search_fallback"` |
| 3 | `--from handle1,handle2`: paginate `/2/profile/{handle}/statuses` (no key) and keyword-filter | when `--from` is passed. `source = "timeline_filter"` |

`source` in the JSON tells you which layer answered. When a search engine answers with a 202 challenge or a region-redirected Bing that ignores `site:`, the payload comes back empty with a `hint` to use the keyless `--from`.

**Optional accelerator, not a dependency**: if `BRAVE_API_KEY` / `EXA_API_KEY` / `TAVILY_API_KEY` is already present in the environment or project `.env`, `x search` runs that Web Search API before the HTML engines (query scoped to `site:x.com`, `source = "web_search_api"`). Without a key the layer is skipped and the keyless chain runs as usual.

> Measured (2026-12-24, zero keys): `x search "openai" --from openai --count 5 --full --json` → `source=timeline_filter`, 25 posts with full text + author + stats. `/2/search` answered 503 directly and through several proxies.

---

## ② Then read: the 16 fxtwitter API v2 routes

No login, no API key, no browser. All under `x-agent-reader x ...` (full reference: [`docs/FX_API_V2.md`](docs/FX_API_V2.md)).

| Capability | Command | Notes |
|---|---|---|
| **Search posts** | `x-agent-reader x search <query> [--count N] [--pages N] [--feed latest\|top\|media] [--from h1,h2] [--full]` | keyword search with multi-layer fallback, `--full` prints full text |
| Search users | `x-agent-reader x typeahead <query>` | autocomplete (upstream 503) |
| Single post | `x-agent-reader x status <id\|url>` | text + full X Article + `quote` + stats |
| Thread | `x-agent-reader x thread <id\|url>` | whole author thread |
| Thread + replies | `x-agent-reader x conversation <id\|url> [--pages N] [--ranking likes\|recency]` | cursor pagination |
| Quotes / reposts | `x-agent-reader x quotes <id\|url>` / `x reposts <id\|url>` | same shape as search |
| Profile | `x-agent-reader x profile <handle\|id:ID\|url> [--about]` | profile / About stats |
| Timeline | `x-agent-reader x statuses <handle> [--pages N] [--count N] [--since TS]` | cursor pagination |
| Articles / media | `x-agent-reader x articles <handle>` / `x media <handle>` | all X Articles / media timeline |
| Followers / following | `x-agent-reader x followers <handle>` / `x following <handle>` | — |
| Trends | `x-agent-reader x trends [--count N]` | Explore trends (1–50) |

Two hard rules built into the v2 client:

- **Custom User-Agent only** (default `XAgentReader/2.2 (...)`; fxtwitter blocks browser UAs). Override with `X_AGENT_READER_FX_UA`.
- **~1000 requests/min per IP**: on 403 / 429 / 451 / 5xx it rotates through the [proxifly/free-proxy-list](https://github.com/proxifly/free-proxy-list) pool — `x-agent-reader proxy status|refresh|test` (`X_AGENT_READER_PROXY_MODE=auto|always|off`).

---

## What x-agent-reader adds over x-reader

| Capability | x-reader | x-agent-reader |
|---|---|---|
| 9 source types: X, web, YouTube, Bilibili, podcast, WeChat, Xiaohongshu, Telegram, RSS | yes | yes (kept) |
| Evidence Receipt: PASS / PARTIAL / FAIL / UNKNOWN | yes | yes |
| CLI, MCP server (`read_url` / `read_batch` / `list_inbox` / `detect_platform`), web app, doctor | yes | yes (+ `x_search` / `x_post` / `x_profile` / `x_trends` / `read_x_thread` / `analyze_x_thread`) |
| 4 Agent Skills: x-reader / link-reader / video / analyzer | yes | yes |
| **X post keyword search** (`x search`, full text / author / stats) | no | yes — zero-key: `/2/search` → HTML engines → `--from` timeline filter (optional Web Search API if you already hold a key) |
| **fxtwitter API v2, all 16 routes** (search first, then single post / X Article / thread / profile / articles / trends) | no | `x-agent-reader x ...` |
| **X full author thread** (walk up to root + down the self-reply chain) | no (single post) | `x-agent-reader thread <url>` |
| **X replies by others / quotes / note text / X Article text** | no | yes |
| **thread coverage in the Evidence Receipt** (`components.thread = PASS`) | no | yes |
| **MCP tool `read_x_thread` / Python `UniversalReader.read_thread()`** | no | yes |
| **Post analytics** (overview stats, top replies, top reply authors) | no | `x-agent-reader analyze <url>` |
| **proxifly free proxy pool** (auto-rotate on rate limits) | no | `x-agent-reader proxy ...` |

```bash
x-agent-reader x search "openai" --count 10 --full              # superset: X post search, full text
x-agent-reader x status https://x.com/alice/status/123456 --json # fxtwitter v2: single post + Article + stats
x-agent-reader https://x.com/elonmusk/status/123456 --json      # x-reader-compatible read + receipt
x-agent-reader thread https://x.com/alice/status/123456 --json  # superset: full X thread deep read
x-agent-reader analyze https://x.com/alice/status/123456 --json # superset: post analytics
x-agent-reader doctor --json
x-agent-reader-web --host 127.0.0.1 --port 8787
```

Full usage guide (Chinese): [docs/USAGE.md](docs/USAGE.md) — install, CLI flags, `x search`,
`thread`, `analyze`, MCP config, Agent Skills, web, Python API, Evidence Receipt.

## Attribution

- [x-reader](https://github.com/runesleo/x-reader) by Leo (MIT) — the complete source of the universal content layer.
- `x-post-fetch` / `x_thread` engine: original `x-thread` by nyanshiba (MIT), port and extensions by Museたん, article fallback by swizardlv.
- fxtwitter API v2: <https://docs.fxembed.com/api/introduction/>; proxy list: <https://github.com/proxifly/free-proxy-list>.

MIT, see [LICENSE](LICENSE).
