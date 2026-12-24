# x-agent-reader

**搜 X 帖子，也读 X 帖子 —— 给 AI Agent 的 X(Twitter) 搜索 + 深度读取器，x-reader 的超集。**

> **不只「能读帖」，现在「能搜帖」。** 2.2.0 起内置 fxtwitter API v2：给一个关键词就能搜遍 X，每条命中直接带回**完整正文 + 作者 + 发布时间 + 互动数据**（views / likes / bookmarks / replies / reposts / quotes）；搜到之后接着读单帖、X Article 全文、整条 thread、评论、引用、主页、热搜。免登录、免 API key、不开浏览器。

`x-agent-reader` 以 [x-reader](https://github.com/runesleo/x-reader) v0.5.2 的完整源码（MIT）为底座：**x-reader 有的功能这里全都有**（同样的九类来源、同样的 Evidence Receipt 四态证据、同样的 CLI / MCP server / Web / 4 个 Agent Skills），并叠加了 x-reader 没有的 **X 帖子搜索（fxtwitter v2）**、**X 全线程引擎**（本仓库 `x-post-fetch` 的原生能力）与**帖子数据分析**（`analyze`）。

一条帖子、一篇文章、一段视频、一期播客，给一个 URL 就行；想找帖子，给一个关键词就行 —— **读到了什么、没读到什么，由 Evidence Receipt 明说**。

---

## ① 先看这个：搜 X 帖子 —— `x-agent-reader x search`

```bash
pip install "x-agent-reader @ git+https://github.com/siweimidu/x-agent-reader.git"

# 关键词搜 X 帖子，每条打印完整正文（不是 140 字摘要）
x-agent-reader x search "openai" --count 10 --full

# 机器可读：results[] 每条带完整正文 + 作者资料 + 互动数据
x-agent-reader x search "白嫖大模型API" --count 20 --full --json

# 只在指定账号的时间线里按关键词筛（免 key；不依赖搜索引擎，上游 503 也照常可用）
x-agent-reader x search "openai model" --from id:12,elonmusk --pages 3 --count 50 --full
```

`--json` 的 `results[]` 每项字段：`id` / `url` / `text`（完整正文）/ `author`（`screen_name`、`name`、`followers`、`avatar_url`…）/ `created_at` / `likes` / `replies` / `reposts` / `quotes` / `bookmarks` / `views` / `media` / `lang`。不加 `--full` 时文本列表每条只打 140 字摘要 + 互动数。

参数：`--count N`（1–100，默认 20）、`--pages N`（1–50，默认 1）、`--feed latest|top|media`、`--from handle1,handle2`、`--full`、`--json`。

搜索链路（**零 API key**，默认全部是公开接口）：

| 层 | 走什么 | 何时生效 |
|---|---|---|
| 1 | fxtwitter `/2/search`（免 key） | 上游恢复即自动生效；当前上游固定 503 |
| 2 | DuckDuckGo / Bing HTML 引擎（免 key），提取 `x.com/<user>/status/<id>` 再并发调 `/2/status/{id}` 补全正文 | `/2/search` 503 时。`source = "web_search_fallback"` |
| 3 | `--from handle1,handle2`：分页拉这些账号的 `/2/profile/{handle}/statuses`（免 key），按关键词全词匹配过滤 | 指定 `--from` 时。`source = "timeline_filter"` |

`--json` 的 `source` 标明这轮实际走的哪一层。搜索引擎给 202 质询、或被重定向到不认 `site:` 的区域版时结果为空并附 `hint`，提示改用免 key 的 `--from`。

**可选加速（不是依赖）**：环境或项目 `.env` 里已有 `BRAVE_API_KEY` / `EXA_API_KEY` / `TAVILY_API_KEY` 任意一个时，`x search` 会在 HTML 引擎之前自动走对应 Web Search API（查询补 `site:x.com`，`source = "web_search_api"`）；没有 key 就跳过，照常走免 key 链路。

> 实测（2026-12-24，零 key）：`x search "openai" --from openai --count 5 --full --json` → `source=timeline_filter`，命中 25 条帖子正文 + 作者 + 互动数据。`/2/search` 经直连和多个代理均为上游 503。

---

## ② 再读：fxtwitter API v2 的 16 条路由

免登录、免 API key、不开浏览器。`x-agent-reader x ...` 子命令，完整参数表与实测坑见 [`docs/FX_API_V2.md`](docs/FX_API_V2.md)。

| 能力 | 命令 | 说明 |
|---|---|---|
| **搜帖** | `x-agent-reader x search <query> [--count N] [--pages N] [--feed latest\|top\|media] [--from h1,h2] [--full]` | 关键词搜索，多层回退，`--full` 输出完整正文 |
| 搜用户 | `x-agent-reader x typeahead <query>` | 自动补全（上游 503） |
| 单帖 | `x-agent-reader x status <id\|url>` | 正文 + X Article 全文 + `quote` + stats |
| 串文 | `x-agent-reader x thread <id\|url>` | 整条 thread |
| 串文 + 回复 | `x-agent-reader x conversation <id\|url> [--pages N] [--ranking likes\|recency]` | 游标分页 |
| 引用 / 转发 | `x-agent-reader x quotes <id\|url>` / `x reposts <id\|url>` | 同 search 形状 |
| 主页 | `x-agent-reader x profile <handle\|id:ID\|url> [--about]` | 资料 / About 统计 |
| 时间线 | `x-agent-reader x statuses <handle> [--pages N] [--count N] [--since TS]` | 游标分页 |
| 文章 / 媒体 | `x-agent-reader x articles <handle>` / `x media <handle>` | 全部 X Article / 媒体时间线 |
| 粉丝 / 关注 | `x-agent-reader x followers <handle>` / `x following <handle>` | — |
| 热搜 | `x-agent-reader x trends [--count N]` | Explore 热搜（1–50） |

**两条硬规则**（v2 客户端内置）：

- **自定义 UA**：默认 `XAgentReader/2.2 (+https://github.com/siweimidu/x-agent-reader)`，浏览器 UA 会被 fxtwitter 拦；`X_AGENT_READER_FX_UA` 可覆盖。
- **每 IP 约 1000 次/分**：403 / 429 / 451 / 5xx 自动轮换 [proxifly/free-proxy-list](https://github.com/proxifly/free-proxy-list) 免费代理：`x-agent-reader proxy status|refresh|test`（`X_AGENT_READER_PROXY_MODE=auto|always|off`）。

---

## 和 x-reader 的差别

| 能力 | x-reader | x-agent-reader |
|---|---|---|
| 9 类来源：X、网页、YouTube、Bilibili、播客、公众号、小红书、Telegram、RSS | ✅ | ✅ 同样全部保留 |
| Evidence Receipt 四态：PASS / PARTIAL / FAIL / UNKNOWN | ✅ | ✅ |
| CLI（单 URL、批量、`--json`、doctor、login、list、clear） | ✅ | ✅ |
| MCP server（`read_url` / `read_batch` / `list_inbox` / `detect_platform`） | ✅ | ✅ + `x_search` / `x_post` / `x_profile` / `x_trends` / `read_x_thread` / `analyze_x_thread` |
| Web 证据回执页（`x-agent-reader-web`） | ✅ | ✅ |
| 4 个 Agent Skills：x-reader / link-reader / video / analyzer | ✅ | ✅ |
| 播客音频预览 · 短/长音频转写 · Groq Whisper | ✅ | ✅ |
| URL 安全校验 · hosted 隔离 · usage metrics | ✅ | ✅ |
| **X 帖子关键词搜索**（`x search`，返回完整正文 / 作者 / 互动数据） | ❌ 不能搜帖 | ✅ 零 key：`/2/search` → HTML 引擎 → `--from` 时间线过滤（自带 key 时可选 Web Search API 加速） |
| **fxtwitter API v2 全 16 条路由**（先搜帖，再读单帖 / X Article 全文 / 串文 / 主页 / 文章列表 / 热搜） | ❌ | ✅ `x-agent-reader x ...` |
| **X 整条作者 thread**（向上溯源到 root + 向下自回复链） | ❌ 只读单帖 | ✅ `x-agent-reader thread` |
| **X 他人回复 / 引用帖 / note 全文 / X Article 全文（含代码块）** | ❌ | ✅ |
| **线程覆盖进 Evidence Receipt**（`components.thread = PASS`） | ❌ `thread_marker` 只能标 PARTIAL | ✅ |
| **`fetch_method: x_thread` 可信读取层** | ❌ | ✅ |
| Python 库 `UniversalReader.read_thread(url)` | ❌ | ✅ |
| **帖子数据分析：评论点赞榜 / 回复榜 / 总览 stats** | ❌ | ✅ `x-agent-reader analyze` |
| **proxifly 免费代理池**（每 IP 1000 次/分被限流时自动轮换） | ❌ | ✅ `x-agent-reader proxy ...` |

### 超集增量（相对 x-reader 多出来的东西）

1. **X 帖子搜索（v2.2.0 头号能力，零 API key）** —— `x-agent-reader x search <query> [--full] [--json]`
   - 关键词搜 X 帖子：`/2/search` 优先；503 时走免 key 的 DuckDuckGo / Bing HTML 引擎，命中的 status ID 并发 `/2/status/{id}` 补全完整正文、作者与 stats。
   - `--from handle1,handle2` 直接在这些账号的时间线里做关键词全词过滤（`timeline_filter`，免 key，上游 503 时也可用）。
   - 自带 `BRAVE_API_KEY` / `EXA_API_KEY` / `TAVILY_API_KEY` 时，可选在 HTML 引擎之前走对应 Web Search API 加速；不配任何 key 照常工作。
   - `--full` 打印每条帖子完整正文；`--count` / `--pages` / `--feed latest|top|media` 控制条数、页数与口径；`--json` 的 `source` 标明实际通道。
   - MCP `x_search(query)`；Python `fx_api.search()` / `fx_api.search_in_timeline()`。
   ```bash
   x-agent-reader x search "openai" --count 10 --full --json
   x-agent-reader x search "openai model" --from id:12,elonmusk --pages 3 --count 50
   ```
2. **fxtwitter v2 全接口 + proxifly 临时代理池**（v2.2.0）
   - `x-agent-reader x search|status|thread|conversation|profile|statuses|articles|media|followers|following|reposts|quotes|trends|typeahead`，覆盖 v2 全 16 条路由
   - 强制自定义 UA（浏览器 UA 会被 fxtwitter 拦）；X Article 全文按 Draft.js 块还原，引用帖里的 Article 一并展开；`extra.stats` 带 `views / likes / bookmarks / replies / reposts / quotes`
   - 被限流（403/429/5xx）自动轮换 [proxifly/free-proxy-list](https://github.com/proxifly/free-proxy-list) 代理：`x-agent-reader proxy status|refresh|test`
   - 完整说明 → [docs/FX_API_V2.md](docs/FX_API_V2.md)
3. **X 全线程深度读** —— `x-agent-reader thread <x-status-url|post-id>`
   从任意一条帖子上溯到 thread 根，再沿作者自回复链向下展平；列出他人回复、递归引用帖、note 长文（页面 HTML 恢复）、X Article 全文（含标题、代码块）；带 `favorite_count`；`--media` 下载照片附件。
   ```bash
   x-agent-reader thread https://x.com/alice/status/123456789 --json
   x-agent-reader thread 123456789 --json          # 也可以只给 post id
   x-agent-reader thread https://x.com/alice/status/123456789 --media --direct-network
   ```
4. **evidence 判据补全** —— thread 读到完：`receipt.components.thread = PASS`；读到一半：`thread_continuation_partial`；老的 `thread_marker=true` 行为不变。
   额外字段：`thread_status`（read/partial）、`thread_posts`、`thread_ancestors`、`thread_replies`、`thread_quoted`、`thread_root_id`、`thread_diagnostics`。
5. **MCP 新工具** —— `read_x_thread(url)`，返回与 CLI `--json` 同形的 payload + receipt + thread 原始 JSON。
6. **Python API** —— `UniversalReader.read_thread(url)`。
7. **`fetch_method: x_thread`** 加入 `_VERIFIED_X_METHODS`，与 oembed / fxtwitter / playwright 同级可信。
8. **帖子数据分析** —— `x-agent-reader analyze <x-status-url|post-id> [--json] [--top N]`
   总览（主帖总赞/均值/最高、可见回复数/作者数/评论总赞、嵌套回复/最大深度/引用帖）+ 评论点赞榜 + 评论回复榜 + 线程主帖点赞榜 + 评论者活跃榜。
   ```bash
   x-agent-reader analyze https://x.com/alice/status/123456789 --json --top 10
   ```
9. **MCP `x_search(query)` / `x_post(post)` / `x_profile(handle)` / `x_trends()` / `analyze_x_thread(url)`**，Python `UniversalReader.analyze_x_thread(url)`。

---

## x-reader 原有的功能（全部保留）

- **通用读取层**：X/Twitter、普通网页/文章、YouTube、Bilibili、小宇宙 / Apple Podcasts、微信公众号、小红书、Telegram、RSS。
- **Evidence Receipt**：`PASS` 原始来源以及回答所需的关键媒体都已读取 / `PARTIAL` 只读到部分 / `FAIL` 无法可靠获取 / `UNKNOWN` 不足以确认。
  - `x-agent-reader <url> --json` 在 payload 里附 `receipt`（`status` / `reason_code` / `components` / `gaps` / …）。
- **CLI**：`x-agent-reader <url> [--json]`、批量、`x-agent-reader doctor [--json]`、`x-agent-reader login <platform>`、`x-agent-reader list|clear`、播客 `--media-preview-seconds` / `--media-full-short` / `--media-full-long`。
- **MCP server**：`x-agent-reader-mcp`（`read_url` / `read_batch` / `list_inbox` / `detect_platform`）。
- **Web**：`x-agent-reader-web --host 127.0.0.1 --port 8787`。
- **4 个 Agent Skills**：`skills/x-agent-reader`（拉原文 + 证据契约）、`skills/link-reader`（丢链接就读）、`skills/video`（视频/播客转录）、`skills/analyzer`（基于证据分析）。
- **音频**：播客音频预览、短音频 / 长音频（<=64 MiB、<=90 min，可续传）全量转写；Groq Whisper `whisper-large-v3`。

## 快速开始

```bash
# 安装（或直接 pip install -e ".[mcp]"）
pip install "x-agent-reader @ git+https://github.com/siweimidu/x-agent-reader.git"

# ① 搜 X 帖子（放最前）
x-agent-reader x search "openai" --count 10 --full       # 每条打印完整正文
x-agent-reader x search "白嫖大模型API" --count 20 --full --json
x-agent-reader x search "openai model" --from id:12,elonmusk --pages 3 --count 50

# ② 读 X：单帖 / 串文 / 主页 / 热搜 / 全线程 / 数据分析
x-agent-reader x status https://x.com/alice/status/123456 --json # fxtwitter v2：单帖 + Article 全文 + stats
x-agent-reader x profile id:12 --json                          # v2 主页（statuses/articles/media/...）
x-agent-reader x trends --count 10                             # v2 热搜
x-agent-reader thread https://x.com/alice/status/123456 --json # 超集：X 全线程深度读
x-agent-reader analyze https://x.com/alice/status/123456 --json # 超集：帖子数据分析

# ③ 读任意链接 / 自检 / 代理池 / Web
x-agent-reader https://x.com/elonmusk/status/123456 --json     # x-reader 同款通用读取 + receipt
x-agent-reader doctor --json                                   # 只读自检
x-agent-reader proxy status                                    # proxifly 代理池状态
x-agent-reader-web --host 127.0.0.1 --port 8787                # Evidence Receipt 网页
```

老名字 `x-reader` / `x-reader-mcp` / `x-reader-web` 仍作为 console script 的别名保留。

**完整使用教程 → [docs/USAGE.md](docs/USAGE.md)**：安装、CLI 全参数、`x search` / `thread` / `analyze` 子命令、
MCP 配置、4 个 Agent Skill、Web 页、Python API、Evidence Receipt 读法、环境变量。

## 仓库结构

```
x-agent-reader/
├── x_agent_reader/          # 通用读取层（x-reader 全量源码改名而来）
│   ├── cli.py               # x-agent-reader CLI（含 x search / thread / analyze 子命令）
│   ├── reader.py            # UniversalReader（含 read_thread / analyze_x_thread）
│   ├── evidence.py          # Evidence Receipt 状态机（含 thread 覆盖）
│   ├── schema.py            # UnifiedContent
│   ├── analytics.py         # ★ 帖子数据分析（stats + 评论点赞/回复榜）
│   ├── fx_cli.py            # ★ fxtwitter v2 / proxy 子命令（x search 在列首）
│   ├── mcp_server.py        # MCP server（+ x_search / x_post / x_profile / x_trends / read_x_thread / analyze_x_thread）
│   ├── web_app.py           # 证据回执网页
│   ├── doctor.py            # doctor 自检
│   └── fetchers/
│       ├── x_thread.py      # ★ x-post-fetch 全线程引擎（vendored）
│       ├── x_thread_bridge.py # ★ x_thread → from_twitter payload 桥
│       ├── fx_api.py        # ★ fxtwitter API v2 客户端（16 路由 / 搜索多层回退 / Article 渲染 / 轮换重试）
│       ├── proxy_pool.py    # ★ proxifly 免费代理池（缓存 / 冷却 / 轮换）
│       ├── twitter.py ...   # 原有 9 类来源 fetcher
├── skills/                 # x-agent-reader / link-reader / video / analyzer
├── x-post-fetch/            # 原 x-post-fetch 技能 + 引擎（原样保留）
├── tests/                  # x-reader 全量测试 + test_x_thread_integration.py + test_analytics.py
├── docs/                   # EVIDENCE_RECEIPT 等
└── README.md / LICENSE / pyproject.toml
```

## 致谢与来源

- [x-reader](https://github.com/runesleo/x-reader)（作者 Leo，MIT）—— 通用内容读取层的完整来源。
- `x-post-fetch` / `x_thread` engine：原典 `x-thread`（nyanshiba，MIT），移植与扩展 Museたん，文章补全回退 swizardlv。
- 本仓库把两者合并为超集：x-reader 的全部能力 + X 帖子搜索 + X 全线程深度读 + 帖子数据分析。
- fxtwitter API v2：<https://docs.fxembed.com/api/introduction/>；代理清单：<https://github.com/proxifly/free-proxy-list>。

## 许可

MIT，见 [LICENSE](LICENSE)。
