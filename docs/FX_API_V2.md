# fxtwitter API v2 全接口：先搜帖，再读帖 + proxifly 临时代理池

> 自 2.2.0 起内置。免登录、免 API key、不开浏览器。**头号能力是 `x search`：按关键词搜 X 帖子，直接拿回完整正文。**
> 基地址 `https://api.fxtwitter.com`，官方文档 <https://docs.fxembed.com/api/introduction/>。

## 1. 两条硬规则

1. **自定义 User-Agent，绝不用浏览器 UA。** fxtwitter 会拦 `Mozilla/5.0 ...`；默认 UA 是
   `XAgentReader/2.2 (+https://github.com/siweimidu/x-agent-reader)`。环境变量
   `X_AGENT_READER_FX_UA` 可覆盖（例如 `MyBot/1.0`）；如果覆盖值里带 `mozilla/`、`chrome/`、
   `safari/` 等浏览器标记，客户端会自动回退到默认 UA。
2. **每 IP 每分钟约 1000 次。** 客户端按传输通道做 60 秒滑动窗口限流；遇到 403 / 429 / 451 /
   5xx / 网络错误时，自动轮换 proxifly 免费代理池重试（`auto` 模式默认最多 4 个代理）。

## 2. 先搜帖：`x-agent-reader x search`（放在 16 条路由最前）

```bash
x-agent-reader x search "openai" --count 10 --full --json          # 关键词搜帖：完整正文 + 作者 + 互动数据
x-agent-reader x search "白嫖大模型API" --count 20 --full --json    # results[].text 是完整正文
x-agent-reader x search "openai model" --from id:12,elonmusk --pages 3 --count 50 --full
```

参数：`--count N`（1–100，默认 20）、`--pages N`（1–50，默认 1）、`--feed latest|top|media`、`--from h1,h2`（指定账号时间线关键词过滤）、`--full`（打印完整正文）、`--json`。

`--json` 返回 `{ok, source, code, endpoint, query, results[], cursor, reason, hint}`。`results[]` 每项：`id`、`url`、`text`（完整正文）、`author`（`screen_name` / `name` / `followers` / `avatar_url`…）、`created_at`、`likes`、`replies`、`reposts`、`quotes`、`bookmarks`、`views`、`media`、`lang`。`source` 标明实际走的层：`fxtwitter` / `web_search_api` / `web_search_fallback` / `timeline_filter`（见 §6）。

实测（2026-12-24）：零 key 下 `x search "openai" --from openai --count 5 --full --json` → `source = "timeline_filter"`，返回 25 条帖子完整正文 + 作者 + 互动数据；`/2/search` 经直连与多个代理均为上游 503。另用已有 Brave key 验证过 `web_search_api` 通道（`"llm"` → karpathy 等，`likes: 61152` / `views: 22111441`）——那是可选项，不是必需。

## 3. 16 个 v2 接口 → CLI 对照

| # | 路由 | CLI | 说明 |
|---|---|---|---|
| 1 | `/2/search` | `x-agent-reader x search <q> [--from h1,h2] [--full]` | **搜帖**；上游目前 503，见 §6 回退 |
| 2 | `/2/search/users` | Python `fx_api.search_users(q)` | 上游目前 503 |
| 3 | `/2/typeahead` | `x-agent-reader x typeahead <q>` | 自动补全；上游目前 503 |
| 4 | `/2/status/{id}` | `x-agent-reader x status <id\|url>` | 单帖；含 `article` 全文块、`quote`、`views / bookmarks / quotes` |
| 5 | `/2/thread/{id}` | `x-agent-reader x thread <id\|url>` | 同 status，带整条串文 |
| 6 | `/2/conversation/{id}` | `x-agent-reader x conversation <id\|url> --pages N --ranking likes\|recency` | 串文链 + 回复，游标分页 |
| 7 | `/2/status/{id}/reposts` | `x-agent-reader x reposts <id\|url>` | 转发用户列表 |
| 8 | `/2/status/{id}/quotes` | `x-agent-reader x quotes <id\|url>` | 引用帖列表（同 search 形状） |
| 9 | `/2/profile/{handle}` | `x-agent-reader x profile <handle\|id:ID\|url>` | 用户资料；`--about` 走 `/about` |
| 10 | `/2/profile/{handle}/about` | `x-agent-reader x profile ... --about` | 账号 About 统计 |
| 11 | `/2/profile/{handle}/statuses` | `x-agent-reader x statuses <handle> [--pages N --count N --cursor C --since TS]` | 时间线，游标分页 |
| 12 | `/2/profile/{handle}/articles` | `x-agent-reader x articles <handle>` | 全部 X Article |
| 13 | `/2/profile/{handle}/media` | `x-agent-reader x media <handle>` | 媒体时间线 |
| 14 | `/2/profile/{handle}/followers` | `x-agent-reader x followers <handle>` | 粉丝列表 |
| 15 | `/2/profile/{handle}/following` | `x-agent-reader x following <handle>` | 关注列表 |
| 16 | `/2/trends` | `x-agent-reader x trends [--count N]` | 热搜；上游目前只接受 `type=trending`，`count` 1–50 |

所有子命令都支持 `--json`（机器可读）与 `--help`。

```bash
x-agent-reader x status https://x.com/jack/status/20 --json
x-agent-reader x status 2099649359017046048            # X Article 帖，正文约 1 万字
x-agent-reader x thread 20
x-agent-reader x profile id:12                         # 纯 handle 偶发 404 时用 id:<数字ID>
x-agent-reader x articles id:12 --count 20 --pages 3
x-agent-reader x statuses id:12 --pages 2 --count 50 --cursor <bottom>
x-agent-reader x trends --count 10
x-agent-reader x search "openai" --count 10 --full --json   # 搜帖（放最前）
x-agent-reader x search "白嫖大模型API" --full        # 每条结果打印完整正文（不是 140 字摘要）
```

`handle` 参数接受 `jack`、`@jack`、`id:12`、`https://x.com/jack`。
列表类命令（`statuses / articles / media / reposts / quotes / search`）都支持 `--full` 输出整段正文。
`x search` 不需要任何 API key（默认走 `/2/search` → 免 key HTML 引擎 → `--from` 时间线过滤）。
如果你自己已经有 `BRAVE_API_KEY`（或 `EXA_API_KEY` / `TAVILY_API_KEY`），写进项目目录的 `.env`
即可让它成为可选的加速层；`.env` 由 CLI 启动时经 `load_dotenv()` 自动加载。

## 4. Article 全文怎么落地

`/2/status/{id}` 的 `status.article` 是 X Article 原始结构：

- `title`、`preview_text`、`media_entities`
- `content.blocks[]`：Draft.js 块（`unstyled` / `header-two` / `unordered-list-item` / `blockquote` / `atomic` …）
- `content.entityMap[]`：`LINK` / `IMAGE` / `DIVIDER` 实体，`entityRanges[].key` 是数组下标

`fx_api.render_article()` 把块还原为正文：标题、段落、列表前缀、链接 URL、媒体 URL 全部保留。
`fx_api.full_text(tweet)` 输出 `status.text + Article 全文`；引用帖里的 Article 由
`full_text(tweet, include_quoted=True)` 递归展开。

主入口 `x-agent-reader <x-url> --json` 的 `_fetch_via_fxtwitter` 已切到 v2：

- `extra.fetch_method = "fxtwitter"`
- `extra.stats = {views, likes, bookmarks, replies, reposts, quotes}`
- `extra.article_status = "present"` 时 `content` 里带 Article 全文，`extra.article_chars` 是正文字符数

实测：`x-agent-reader https://x.com/jack/status/2099649359017046048 --json` → `content` 10,659 字。

## 5. proxifly 临时代理池

来源：<https://github.com/proxifly/free-proxy-list>（`proxies/all/data.json`，约 15,500 条：
socks5 7,682 / http 6,265 / socks4 894 / https 701）。

| 环境变量 | 默认 | 作用 |
|---|---|---|
| `X_AGENT_READER_PROXY_MODE` | `auto` | `auto`=先走默认通道（Clash/环境代理/直连），403/429/5xx 再轮换；`always`=直接走免费池；`off`=关闭轮换 |
| `X_AGENT_READER_PROXY_LIST` | 无 | 本地 proxifly 格式 JSON（如 `proxifly/live-http.json`），跳过下载 |
| `X_AGENT_READER_PROXY_CACHE` | `~/.cache/x-agent-reader/proxifly.json` | 清单缓存 |
| `X_AGENT_READER_PROXY_REFRESH_HOURS` | `6` | 超过该小时数自动重下 |
| `X_AGENT_READER_PROXY_COOLDOWN` | `120` | 失败代理冷却秒数（写入同目录 `.dead.json`） |
| `X_AGENT_READER_PROXY_MAX_TRIES` | `4` | 单次请求最多换几个代理 |
| `X_AGENT_READER_PROXY_HTTP_ONLY` | `0` | 设为 `1` 跳过 socks（socks 需要 `PySocks`，已列入依赖） |
| `X_AGENT_READER_FX_UA` | 见 §1 | fxtwitter 自定义 UA |
| `X_AGENT_READER_FX_RATE_LIMIT` | `1000` | 每传输通道 60 秒本地预算 |
| `X_AGENT_READER_FX_TIMEOUT` | `15` | 单次请求超时秒数 |
| `BRAVE_API_KEY` / `BRAVE_SEARCH_API_KEY` | 无 | 可选：search 回退走 Brave Web Search API |
| `EXA_API_KEY` | 无 | 可选：search 回退走 Exa `/search` |
| `TAVILY_API_KEY` | 无 | 可选：search 回退走 Tavily `/search` |

```bash
x-agent-reader proxy status            # 条目数 / 可用数 / 冷却数 / 协议分布 / 是否过期
x-agent-reader proxy refresh           # 重新下载清单（实测 2.8s / 15,542 条）
x-agent-reader proxy test --count 4    # 用 /2/status/20 实测存活率
```

轮换规则：

- **会轮换**：403、408、425、429、451、500、502、503、504、连接错误/超时、本地预算耗尽（429）。
- **不轮换**：404（帖子/用户不存在，直接 `FxNotFound`）、`/2/search` 的 503（直接
  `FxSearchUnavailable`，交给回退逻辑）。
- 失败的代理进入冷却并从轮换序列跳过；成功的移出冷却。
- 免费代理命中率约 4–5%、延迟 60 ms–2 s，随时掉线；只用于读公开内容，登录态请求走默认通道。

## 6. 搜索回退链（`/2/search` 503 时）—— 默认零 API key

`/2/search` 当前固定返回 `503 X/Twitter search is unavailable due to current API limitations.`

1. 第一层：`fx_api.search()` 先试 `/2/search`（免 key；上游恢复后自动生效，`source = "fxtwitter"`）。
2. 第二层：503 → `search_fallback()`：走免 key 的 DuckDuckGo HTML / Bing → 提取
   `x.com/<user>/status/<id>` → 并发 `/2/status/{id}` 补全正文（`source = "web_search_fallback"`）。
   部分网络下搜索引擎会给 202 质询，或把 `www.bing.com` 重定向到 `cn.bing.com` 后忽略 `site:`
   （本机实测即如此）——此时返回空结果并附 `hint`，改用第三层。
3. 第三层：`--from handle1,handle2`（Python: `fx_api.search_in_timeline()`，免 key）：分页拉这些
   账号的 `/2/profile/{handle}/statuses`（自动至少 3 页 / 50 条），按关键词全词匹配过滤，
   `source = "timeline_filter"`。
4. 可选加速（仅当环境或 `.env` 里**已经**有 key 时生效，不是依赖）：`BRAVE_API_KEY` / `EXA_API_KEY` /
   `TAVILY_API_KEY` 任意一个 → 在 HTML 引擎之前先走对应 Web Search API（查询自动补 `site:x.com`，
   `source = "web_search_api"`），命中再经 `/2/status/{id}` 补全正文。

实测（2026-12-24）：零 key 下 `x search "openai" --from openai --count 5 --full --json` → `source = "timeline_filter"`，命中 25 条帖子正文 + 作者 + stats；无 key 且未给 `--from` 时，`/2/search` 503 → HTML 引擎返回空 + `hint`；带已有 Brave key 时同一查询走 `web_search_api` 返回完整正文 + 互动数据（仅验证用）。

```bash
x-agent-reader x search "openai" --count 10
x-agent-reader x search "openai" --from openai --count 10 --full   # 零 key，实测可用（source=timeline_filter）
x-agent-reader x search "openai model" --from id:12,elonmusk --pages 3 --count 50
```

## 7. 实测过的上游坑（2026-12-24）

- `/2/profile/<handle>` 对纯 handle 有时 404 `User not found`；`/2/profile/id:<数字ID>` 稳定
  200。拿到数字 ID 后优先用 `id:` 形式。
- `/2/profile/{handle}/statuses` 当天多次返回 404 / 500 / 连接被重置，属上游波动；客户端会把
  它当可重试错误轮换代理，仍失败则把最后一次错误原样抛出。
- `/2/status/{id}/quotes` 与 `/2/search` 共用搜索后端，503 时同样抛 `FxSearchUnavailable`。
- `/2/trends` 偶发返回空数组（`timeline_type=trending`, `trends=[]`），重试或换时间即可。
- `/2/typeahead`、`/2/search`、`/2/search/users` 固定 503。
- 用 `Mozilla/5.0 ...` 请求 `api.fxtwitter.com` 会被直接拦；`MyBot/1.0` / 默认 UA 正常 200。

## 8. 写进 CLAUDE.md / 系统提示词

```text
要搜 X 上的帖子：x-agent-reader x search "<关键词>" --full --json
（fxtwitter v2 /2/search；全程零 API key，503 时先走免 key HTML 引擎，再不行用
--from <handle> 做时间线关键词过滤，同样免 key），直接读 results[].text。
遇到 X 帖子或 X Article 链接，优先用自定义 UA（非 Mozilla）请求
https://api.fxtwitter.com/2/status/<帖子ID> 获取正文与 Article 全文，
不启动浏览器；本地用 `x-agent-reader x status <id|url> --json`。
被限流（403/429）时自动轮换 proxifly 代理池，无需手工切 IP。
```

## 9. Python API

```python
from x_agent_reader.fetchers import fx_api

hits = fx_api.search("openai", count=20)        # 搜帖：/2/search + 自动回退
hits = fx_api.search("openai", count=20, pages=2, feed="latest")
hits = fx_api.search("openai model", handles=["id:12", "elonmusk"], pages=3, count=50)
data = fx_api.status("20")                     # /2/status/20
text = fx_api.full_text(data["status"])        # 正文 + X Article 全文
shaped = fx_api.shape_status(data["status"])   # id/url/author/stats/article/quote/media

fx_api.thread("20")
fx_api.conversation("20", ranking="likes", pages=2)
fx_api.profile("id:12")
fx_api.profile_statuses("id:12", pages=3, count=50)
fx_api.profile_articles("id:12", pages=2)
fx_api.status_reposts("20", count=20)
fx_api.status_quotes("20", count=20)
fx_api.trends(count=20)
fx_api.search("openai", fallback=True)
fx_api.search_in_timeline(["id:12"], "openai model", pages=3, count=50)
```

MCP 工具（`x-agent-reader-mcp`）：`x_post(post)`、`x_profile(handle)`、`x_trends()`、
`x_search(query)`，均返回 `{"ok": true, "source": "fxtwitter-v2", ...}` 或稳定 JSON 错误。

## 10. 测试

```bash
python -m unittest tests.test_fx_api tests.test_proxy_pool -v
```

覆盖：浏览器 UA 自动替换、429 轮换代理并带自定义 UA、404/503 不轮换、Article 渲染与引用
Article、stats 字段、各端点路径/参数、conversation 游标分页、search 四层回退、时间线关键词过滤。
