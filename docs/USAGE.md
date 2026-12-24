# x-agent-reader 使用教程

从安装到四类入口（CLI / MCP / Agent Skill / Web）的完整用法。

## 0. 准备

- Python ≥ 3.10
- 核心依赖：`requests`、`feedparser`、`python-dotenv`、`loguru`、`idna`、`html5lib`
- 可选：`mcp[cli]`（MCP server）、`playwright`（登录页兜底）、`faster-whisper`（本地转写）、`telethon`（Telegram）

## 1. 安装

```bash
# 直接从 GitHub 装
python -m pip install "x-agent-reader @ git+https://github.com/siweimidu/x-agent-reader.git"

# 或克隆源码（开发用，带 MCP 依赖）
git clone https://github.com/siweimidu/x-agent-reader.git
cd x-agent-reader
python -m pip install -e ".[mcp]"           # 可选 extra: [browser] [media] [telegram] [all]
```

装完先自检（只读，不改任何东西）：

```bash
x-agent-reader doctor          # 文字版
x-agent-reader doctor --json   # 给程序读
```

`doctor` 会把每项标成 `OK` / `MISSING` / `BLOCKED` / `INFO`，附 `fix_by`（agent 还是 user）和下一步命令。
Core 全 OK 就能用；Optional 项对应特定来源（yt-dlp→YouTube/Bilibili、GROQ_API_KEY→转写、Playwright→登录页…）。

老名字 `x-reader` / `x-reader-mcp` / `x-reader-web` 仍可用（console script 别名）。

## 2. CLI 速查

```bash
x-agent-reader <url>                  # 读一个 URL，打印正文
x-agent-reader <url> --json           # 完整 UnifiedContent + Evidence Receipt（机器可读，UTF-8）
x-agent-reader <url1> <url2>          # 批量
x-agent-reader --help                 # 全部用法

# X 全线程深度读（超集新增）
x-agent-reader thread <x-status-url|post-id> [--json] [--media] [--direct-network]

# 帖子数据分析（超集新增）
x-agent-reader analyze <x-status-url|post-id> [--json] [--top N] [--direct-network]

# 搜 X 帖子（超集新增，v2.2.0 头号能力）—— 放在最前
x-agent-reader x search "<query>" --count 10 --full --json          # 关键词搜帖：完整正文 + 作者 + 互动数据
x-agent-reader x search "<query>" --from id:12,elonmusk --pages 3 --count 50 --full   # 指定账号时间线内关键词过滤

# fxtwitter v2 全接口（超集新增，v2.2.0）
x-agent-reader x search|status|thread|conversation|profile|statuses|articles|media|followers|following|reposts|quotes|trends|typeahead ...
x-agent-reader proxy status|refresh|test

# 播客/音频（需显式开启）
x-agent-reader <podcast-url> --media-preview-seconds 12 --json   # 1–30 秒本地 ASR，永远 PARTIAL
x-agent-reader <podcast-url> --media-full-short --json            # <=2 MiB / <=120 s 全量
x-agent-reader <podcast-url> --media-full-long --json             # <=64 MiB / <=90 min，可续传

x-agent-reader login <platform> [--headless]   # xhs | wechat | twitter，一次性本地登录
x-agent-reader list                            # 看 unified_inbox.json
x-agent-reader clear                           # 清空 inbox
```

退出码：0 = 成功；1 = 读取失败 / 参数错；JSON 模式下出错也返回 `{"ok": false, "error": "...", "error_type": "..."}`。

`x-agent-reader <url> --json` 的字段（示意）：

```json
{
  "source_type": "twitter",
  "source_name": "@alice",
  "title": "...",
  "content": "……正文……",
  "url": "https://x.com/alice/status/123",
  "media_type": "text",
  "extra": {
    "likes": 12, "retweets": 0,
    "fetch_method": "oembed",
    "post_id_verified": true,
    "media_status": "none",
    "structure_status": "verified"
  },
  "receipt": {
    "status": "PASS",
    "reason_code": "source_complete",
    "evidence": "the source text was retrieved and covers the post",
    "components": {"post_text": "PASS"},
    "gaps": []
  }
}
```

## 3. 搜 X 帖子 —— `x-agent-reader x search`（v2.2.0 头号能力）

给一个关键词，搜遍 X 的帖子。免登录、免 API key、不开浏览器——**全程零 API key**：fxtwitter 公开接口、DuckDuckGo / Bing HTML 引擎、`--from` 时间线过滤都不需要任何 key。

```bash
x-agent-reader x search "openai" --count 10 --full                    # 每条打印完整正文（不是 140 字摘要）
x-agent-reader x search "白嫖大模型API" --count 20 --full --json       # 机器可读：results[] 每条带完整正文 / 作者 / stats
x-agent-reader x search "openai model" --from id:12,elonmusk --pages 3 --count 50 --full   # 只在指定账号时间线里筛
```

参数：`--count N`（1–100，默认 20）、`--pages N`（1–50，默认 1）、`--feed latest|top|media`、`--from handle1,handle2`、`--full`、`--json`。

`--json` 里 `results[]` 每项字段：

| 字段 | 含义 |
|---|---|
| `id` / `url` | 帖子 ID 与 `https://x.com/<author>/status/<id>` |
| `text` | 帖子完整正文（长帖 / note 全文） |
| `author` | 作者资料：`screen_name`、`name`、`followers`、`avatar_url`、`description`… |
| `created_at` / `created_timestamp` | 发布时间 |
| `likes` / `replies` / `reposts` / `quotes` / `bookmarks` / `views` | 互动数据 |
| `media` / `lang` | 附件、语言 |

搜索链路（**零 API key**，自动；`--json` 的 `source` 标明实际走了哪层）：

| 层 | 走什么 | `source` |
|---|---|---|
| 1 | fxtwitter `/2/search`（免 key），上游恢复即自动生效；当前上游固定 503 | `fxtwitter` |
| 2 | 免 key 的 DuckDuckGo / Bing HTML 引擎，提取 status ID 再经 `/2/status/{id}` 补全正文 | `web_search_fallback` |
| 3 | `--from handle1,handle2`：分页拉 `/2/profile/{handle}/statuses`（免 key）后按关键词全词匹配过滤（自动至少 3 页 / 50 条） | `timeline_filter` |

上游 `/2/search` 当前固定 503；无 key 的 HTML 引擎在部分网络会碰到 202 质询或区域重定向到不认 `site:` 的 Bing（本机实测即如此，返回空 + `hint`），此时用免 key 的 `--from`——实测 `x search "openai" --from openai --count 5 --full --json` → `source=timeline_filter`，25 条。

可选加速（不是依赖）：环境或项目 `.env` 里已有 `BRAVE_API_KEY` / `EXA_API_KEY` / `TAVILY_API_KEY` 任意一个时，会在 HTML 引擎之前自动走对应 Web Search API（查询补 `site:x.com`，`source = "web_search_api"`）；没有就跳过，不配任何 key 照常工作。

MCP 工具 `x_search(query)`；Python `fx_api.search(query, count=20, pages=1, feed="latest", handles=None)` / `fx_api.search_in_timeline(handles, query, pages=3, count=50)`。实测记录与上游坑见 [`FX_API_V2.md`](FX_API_V2.md)。

## 4. X 全线程深度读 —— `x-agent-reader thread`

普通的 `x-agent-reader <x-url>` 读的是**这一条帖子**（x-reader 的五级兜底：oEmbed → FxTwitter → Article/Jina → Jina Reader → Playwright）。`thread` 子命令走 **x_thread 引擎**（纯标准库 HTTPS、无浏览器 / 无登录 / 无 API key），把整条线索一次读全：

```bash
x-agent-reader thread https://x.com/alice/status/123456789 --json
x-agent-reader thread 123456789 --json          # 裸 post id 也行
x-agent-reader thread https://x.com/alice/status/123456789 --media --direct-network
```

读什么：

- 任意一条帖子 → 向上走 `in_reply_to` 到 thread root → 沿作者自回复链向下展平（ancestors + posts）
- 他人回复（公开页可见的下限）、递归引用帖（quoted）
- note 长文（`note_full_text` 页面 HTML 恢复）、X Article 全文（含标题与代码块）
- 每条带 `favorite_count`

`--json` 输出里除统一字段和 `receipt` 外，还有：

| 字段 | 含义 |
|---|---|
| `thread_status` | `read`（整条读完）/ `partial` |
| `thread_posts` / `thread_ancestors` / `thread_replies` / `thread_quoted` | 各层数量 |
| `thread_root_id` | thread 根的 post id |
| `thread_diagnostics` | `{chain_ok, start_included, notes_completed, uncompleted_longform, ...}` |
| `thread` | 结构化 thread 原始 JSON（posts / ancestors / replies / quoted） |

`--media`：下载照片附件到 `~/workspace/x-thread-media/<post id>/`（默认 20 个、20MB 上限）。
`--direct-network`：直接解析 DNS 并直连（fail-closed，不走代理）。

## 4.1 帖子数据分析 —— `x-agent-reader analyze`

`thread` 拉回来的原始数据可以直接算成统计：这条帖子总赞多少、哪条评论点赞最高、哪条评论回复最多。

```bash
x-agent-reader analyze https://x.com/alice/status/123456789
x-agent-reader analyze 123456789 --json --top 10
x-agent-reader analyze https://x.com/alice/status/123456789 --top 5 --direct-network
```

`--json` 字段：

| 字段 | 含义 |
|---|---|
| `stats.thread_posts` / `thread_likes_total` / `thread_likes_avg` / `thread_likes_max` | 线程帖数、主帖总赞、均值、最高 |
| `stats.replies_visible` / `reply_authors` / `replies_likes_total` / `replies_likes_avg` / `replies_likes_max` | 可见回复数、作者数、评论点赞统计 |
| `stats.nested_replies` / `reply_depth_max` | 嵌套回复条数、最大回复深度 |
| `stats.quoted_posts` / `excluded` | 引用帖数、被折叠数 |
| `top_replies` | 评论点赞榜：`rank` / `id` / `author` / `text` / `likes` / `replies` / `engagement` / `created_at` / `url` |
| `top_replies_by_replies` | 评论回复榜（按 `replies` 排） |
| `top_posts` | 线程主帖点赞榜 |
| `top_reply_authors` | 评论者活跃榜（条数 / 累计赞 / 最高赞） |
| `notes` | 口径说明 |

口径：`replies` = 可见回复里 `parent` 指向该评论的条数（下界）；`engagement = likes + 2 * replies`；
曝光量 / 转发数未公开，不纳入指标。回复样本只是公开页可见的部分。
无 `--json` 时打印中文报告（总览 → 评论点赞榜 → 评论回复榜 → 评论者活跃榜）。

## 4.2 fxtwitter v2 全接口 + proxifly 代理池 —— `x-agent-reader x ...`

免登录、免 API key、不开浏览器。基地址 `api.fxtwitter.com`，覆盖官方路由表 16 条接口：

```bash
x-agent-reader x search "openai" --count 10 --full --json       # ① 搜帖：完整正文 + 作者 + 互动数据
x-agent-reader x search "openai" --from id:12,elonmusk          # 指定账号时间线关键词过滤
x-agent-reader x status https://x.com/jack/status/20 --json    # 单帖 + article 全文 + stats
x-agent-reader x thread 20                                     # 串文展开
x-agent-reader x conversation 20 --pages 2 --ranking likes     # 串文 + 回复
x-agent-reader x profile id:12 --json                          # 用户资料（--about 看 About）
x-agent-reader x statuses id:12 --pages 2 --count 50           # 时间线（游标分页）
x-agent-reader x articles id:12                                # 全部 X Article
x-agent-reader x media id:12                                   # 媒体时间线
x-agent-reader x followers id:12 / following id:12
x-agent-reader x reposts 20 / quotes 20
x-agent-reader x trends --count 10                             # 热搜
x-agent-reader x typeahead "open"                              # 上游目前 503
x-agent-reader proxy status|refresh|test                       # proxifly 免费代理池
```

两条硬规则：**自定义 UA**（默认 `XAgentReader/2.2 (...)`，浏览器 UA 会被拦）、**每 IP 1000 次/分**
（403/429/5xx 自动轮换 proxifly 代理）。`x search` 先试 `/2/search`，503 时走免 key 的
DuckDuckGo / Bing HTML → `--from` 时间线过滤（自带 Brave / Exa / Tavily key 时可选先用 Web Search API 加速）。完整接口表、环境变量、实测坑与系统提示词片段见
[`docs/FX_API_V2.md`](FX_API_V2.md)。

## 5. MCP server

```bash
x-agent-reader-mcp                                # 默认 stdio
x-agent-reader-mcp --transport sse --port 8000    # SSE，默认只绑 127.0.0.1
```

客户端配置（stdio）：

```json
{
  "mcpServers": {
    "x-agent-reader": {
      "command": "x-agent-reader-mcp",
      "args": []
    }
  }
}
```

工厂已带 `.mcp.json` / `mcp.json`（Claude Code 插件用 `uv run --directory ${CLAUDE_PLUGIN_ROOT} --extra mcp x-agent-reader-mcp`）。

10 个工具（前 4 个是 fxtwitter v2，按「先搜后读」排）：

| 工具 | 入参 | 说明 |
|---|---|---|
| **`x_search`** | `{"query": str}` | 超集新增：关键词搜 X 帖子（fxtwitter v2；零 key，HTML 引擎 / `--from` 时间线过滤），返回 `results[]` 完整正文、作者、stats |
| **`x_post`** | `{"post": str}` | 超集新增：单帖 + X Article 全文 + 引用帖 + stats |
| **`x_profile`** | `{"handle": str}` | 超集新增：X 主页（handle / `id:ID` / URL） |
| **`x_trends`** | `{}` | 超集新增：X Explore 热搜 |
| `read_url` | `{"url": str}` | 读一个 URL，返回 payload + receipt |
| `read_batch` | `{"urls": [str]}` | 批量读 |
| `list_inbox` | `{}` | 看收件箱 |
| `detect_platform` | `{"url": str}` | 判平台（x / youtube / …） |
| **`read_x_thread`** | `{"url": str}` | 超集新增：X 全线程深度读 |
| **`analyze_x_thread`** | `{"url": str}` | 超集新增：帖子数据分析（stats + 评论榜） |

外部绑定默认被拒（`--host 0.0.0.0` 需显式 `--allow-external`）。

## 6. Agent Skills

`skills/` 下有 4 个 skill（都是 SKILL.md 形态）：

| skill | 用途 |
|---|---|
| `x-agent-reader` | 主 skill：读原文 + 证据契约（先确认 source coverage，再分析） |
| `link-reader` | 「丢链接就读」工作流：读原文 → 说缺什么 → 解读 → 判断 |
| `video` | 视频 / 播客：字幕 / 转录 / 总结 |
| `analyzer` | 基于已读到的证据做结构化分析 |

安装：

```bash
npx skills add siweimidu/x-agent-reader --skill x-agent-reader -g -y
# 或 Windows PowerShell（同时装 x-agent-reader + x-post-fetch 两个技能）
pwsh .\install.ps1
```

之后对宿主说「搜一下推特上关于 X 的帖子」或「读一下这个链接 / 这条推文说了啥」即可。

## 7. Web 证据回执页

```bash
x-agent-reader-web --host 127.0.0.1 --port 8787
```

浏览器打开 → 生成 Evidence Receipt。

## 8. Python 库

```python
import asyncio
from x_agent_reader.reader import UniversalReader
from x_agent_reader.fetchers import fx_api

async def main():
    hits = fx_api.search("openai", count=10)                          # 超集：搜 X 帖子
    print(hits["source"], hits["results"][0]["text"][:200])
    r = UniversalReader()
    c = await r.read("https://x.com/alice/status/123456789")     # 普通读取
    t = await r.read_thread("https://x.com/alice/status/123456789")  # 超集：X 全线程
    print(c.content[:200], t.extra["thread_status"])
    a = await r.analyze_x_thread("https://x.com/alice/status/123456789")  # 超集：帖子数据分析
    print(a["top_replies"][0]["author"], a["stats"]["replies_visible"])

asyncio.run(main())
```

## 9. Evidence Receipt 怎么看

`receipt.status` 四态：

| 状态 | 含义 |
|---|---|
| `PASS` | 原始来源（以及回答所需的关键媒体）确实读到 |
| `PARTIAL` | 只读到一部分 / 还有未验证的层 |
| `FAIL` | 取不到（登录墙 / 删除 / 空响应） |
| `UNKNOWN` | 不足以确认 |

`receipt.components` 是分项（`post_text`、`attached_media`、`thread`、`article_body`…），`gaps` 是缺口列表。
关键字段在 `extra` 里：`fetch_method`、`post_id_verified`、`media_status`、`structure_status`、`quote_status`、`poll_status`、`article_status`、`thread_status`。

和超集相关的两条：

- `thread_status == "read"` → `components.thread == PASS`
- 老 `thread_marker == true`（未读全线程）→ `components.thread == PARTIAL`、`thread_continuation_unread`

## 10. 环境变量（`.env` 或 shell）

| 变量 | 用途 |
|---|---|
| `GROQ_API_KEY` | 无字幕视频转写（whisper-large-v3） |
| `TG_API_ID` / `TG_API_HASH` | Telegram 频道读取（Telethon） |
| `OUTPUT_DIR` | 输出目录（默认 `./output`） |
| `INBOX_FILE` | UnifiedInbox 路径（默认 `./unified_inbox.json`） |
| `X_AGENT_READER_ALLOWED_PLATFORMS` | hosted 模式限制允许的平台（逗号分隔） |
| `X_AGENT_READER_HOSTED=1` | hosted 上下文（屏蔽本地 secret） |
| `X_AGENT_READER_FX_UA` | fxtwitter 自定义 UA（浏览器 UA 自动替换为默认值） |
| `X_AGENT_READER_FX_RATE_LIMIT` | 每传输通道 60 秒本地请求预算（默认 1000） |
| `X_AGENT_READER_PROXY_MODE` | `auto`（默认）/ `always` / `off`：被限流时是否轮换 proxifly 代理 |
| `X_AGENT_READER_PROXY_LIST` | 本地 proxifly 格式 JSON（跳过下载） |
| `X_AGENT_READER_PROXY_CACHE` | 代理清单缓存路径（默认 `~/.cache/x-agent-reader/proxifly.json`） |
| `X_AGENT_READER_PROXY_COOLDOWN` | 失败代理冷却秒数（默认 120） |
| `X_AGENT_READER_PROXY_MAX_TRIES` | 单次请求最多尝试的代理数（默认 4） |
| `BRAVE_API_KEY` / `EXA_API_KEY` / `TAVILY_API_KEY` | 可选（不是依赖）：自带 key 时 `x search` 在 HTML 引擎之前走对应 Web Search API 加速，结果自动补 `site:x.com` |

完整文档：`docs/EVIDENCE_RECEIPT.md`（回执判据）、`docs/SUPERSET.md`（超集增量）、`install.md`（给 Agent 的安装指引）。
