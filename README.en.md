# x-agent-reader

**The superset of x-reader — a universal content reader for AI agents, plus deep X/Twitter thread reading.**

Built on the complete x-reader v0.5.2 source (MIT): every x-reader capability is here
(the same nine source types, the same Evidence Receipt four-state contract, the same
CLI / MCP server / web app / four Agent Skills), plus the **X full-thread engine**
from this repo's own x-post-fetch.

## What x-agent-reader adds over x-reader

| Capability | x-reader | x-agent-reader |
|---|---|---|
| 9 source types: X, web, YouTube, Bilibili, podcast, WeChat, Xiaohongshu, Telegram, RSS | yes | yes (kept) |
| Evidence Receipt: PASS / PARTIAL / FAIL / UNKNOWN | yes | yes |
| CLI, MCP server (`read_url` / `read_batch` / `list_inbox` / `detect_platform`), web app, doctor | yes | yes |
| 4 Agent Skills: x-reader / link-reader / video / analyzer | yes | yes |
| **X full author thread** (walk up to root + down the self-reply chain) | no (single post) | `x-agent-reader thread <url>` |
| **X replies by others / quotes / note text / X Article text** | no | yes |
| **thread coverage in the Evidence Receipt** (`components.thread = PASS`) | no | yes |
| **MCP tool `read_x_thread` / Python `UniversalReader.read_thread()`** | no | yes |

```bash
x-agent-reader https://x.com/elonmusk/status/123456 --json      # x-reader-compatible read + receipt
x-agent-reader thread https://x.com/alice/status/123456 --json # superset: full X thread deep read
x-agent-reader doctor --json
x-agent-reader-web --host 127.0.0.1 --port 8787
```

Full usage guide (Chinese): [docs/USAGE.md](docs/USAGE.md) — install, CLI flags, `thread`,
MCP config, Agent Skills, web, Python API, Evidence Receipt.

## Attribution

- [x-reader](https://github.com/runesleo/x-reader) by Leo (MIT) — the complete source of the universal content layer.
- `x-post-fetch` / `x_thread` engine: original `x-thread` by nyanshiba (MIT), port and extensions by Museたん, article fallback by swizardlv.

MIT, see [LICENSE](LICENSE).
