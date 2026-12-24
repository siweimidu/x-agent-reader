# fxtwitter API v2 全接口 + proxifly 临时代理池

> 自 2.2.0 起内置。免登录、免 API key、不开浏览器。
> 基地址 `https://api.fxtwitter.com`，官方文档 <https://docs.fxembed.com/api/introduction/>。

## 1. 两条硬规则

1. **自定义 User-Agent，绝不用浏览器 UA。** fxtwitter 会拦 `Mozilla/5.0 ...`；默认 UA 是
   `XAgentReader/2.2 (+https://github.com/siweimidu/x-agent-reader)`。环境变量
   `X_AGENT_READER_FX_UA` 可覆盖（例如 `MyBot/1.0`）；如果覆盖值里带 `mozilla/`、`chrome/`、
   `safari/` 等浏览器标记，客户端会自动回退到默认 UA。
2. **每 IP 每分钟约 1000 次。** 客户端按传输通道做 60 秒滑动窗口限流；遇到 403 / 429 / 451 /
   5xx / 网络错误时，自动轮换 proxifly 免费代理池重试（`auto` 模式默认最多 4 个代理）。

## 2. 16 个 v2 接口 → CLI 对照

| # | 路由 | CLI | 说明 |
|---|---|---|---|
| 1 | `/2/status/{id}` | `x-agent-reader x status <id\|url>` | 单帖；含 `article` 全文块、`quote`、`views / bookmarks / quotes` |
| 2 | `/2/thread/{id}` | `x-agent-reader x thread <id\|url>` | 同 status，带整条串文 |
| 3 | `/2/conversation/{id}` | `x-agent-reader x conversation <id\|url> --pages N --ranking likes\|recency` | 串文链 + 回复，游标分页 |
| 4 | `/2/status/{id}/reposts` | `x-agent-reader x reposts <id\|url>` | 转发用户列表 |
| 5 | `/2/status/{id}/quotes` | `x-agent-reader x quotes <id\|url>` | 引用帖列表（同 search 形状） |
| 6 | `/2/profile/{handle}` | `x-agent-reader x profile <handle\|id:ID\|url>` | 用户资料；`--about` 走 `/about` |
| 7 | `/2/profile/{handle}/about` | `x-agent-reader x profile ... --about` | 账号 About 统计 |
| 8 | `/2/profile/{handle}/statuses` | `x-agent-reader x statuses <handle> [--pages N --count N --cursor C --since TS]` | 时间线，游标分页 |
| 9 | `/2/profile/{handle}/articles` | `x-agent-reader x articles <handle>` | 全部 X Article |
| 10 | `/2/profile/{handle}/media` | `x-agent-reader x media <handle>` | 媒体时间线 |
| 11 | `/2/profile/{handle}/followers` | `x-agent-reader x followers <handle>` | 粉丝列表 |
| 12 | `/2/profile/{handle}/following` | `x-agent-reader x following <handle>` | 关注列表 |
| 13 | `/2/trends` | `x-agent-reader x trends [--count N]` | 热搜；上游目前只接受 `type=trending`，`count` 1–50 |
| 14 | `/2/typeahead` | `x-agent-reader x typeahead <q>` | 自动补全；上游目前 503 |
| 15 | `/2/search` | `x-agent-reader x search <q> [--from h1,h2]` | 上游目前 503，见 §5 回退 |
| 16 | `/2/search/users` | Python `fx_api.search_users(q)` | 上游目前 503 |

所有子命令都支持 `--json`（机器可读）与 `--help`。

```bash
x-agent-reader x status https://x.com/jack/status/20 --json
x-agent-reader x status 2099649359017046048            # X Article 帖，正文约 1 万字
x-agent-reader x thread 20
x-agent-reader x profile id:12                         # 纯 handle 偶发 404 时用 id:<数字ID>
x-agent-reader x articles id:12 --count 20 --pages 3
x-agent-reader x statuses id:12 --pages 2 --count 50 --cursor <bottom>
x-agent-reader x trends --count 10
x-agent-reader x search "openai" --from id:12,elonmusk
x-agent-reader x search "白嫖大模型API" --full        # 每条结果打印完整正文（不是 140 字摘要）
```

`handle` 参数接受 `jack`、`@jack`、`id:12`、`https://x.com/jack`。
列表类命令（`statuses / articles / media / reposts / quotes / search`）都支持 `--full` 输出整段正文。
把 `BRAVE_API_KEY`（或 `EXA_API_KEY` / `TAVILY_API_KEY`）写进项目目录的 `.env` 即可让 `x search`
在 `/2/search` 503 时走 Web Search API 回退；`.env` 由 CLI 启动时经 `load_dotenv()` 自动加载。

## 3. Article 全文怎么落地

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

## 4. proxifly 临时代理池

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

## 5. 搜索 503 的三层回退

`/2/search` 当前固定返回 `503 X/Twitter search is unavailable due to current API limitations.`

1. `fx_api.search()` 先试 `/2/search`（上游恢复后自动生效）。
2. 503 → `search_fallback()`：查询自动补 `site:x.com`，先走可选 API provider（配了
   `BRAVE_API_KEY` / `EXA_API_KEY` / `TAVILY_API_KEY` 时，`source = "web_search_api"`），
   没有 key 再走 DuckDuckGo HTML / Bing → 提取 `x.com/<user>/status/<id>` → 并发
   `/2/status/{id}` 补全正文。部分网络下搜索引擎会给 202 质询或忽略 `site:`，此时返回空结果
   并附 `hint`。
3. 指定 `--from handle1,handle2`（Python: `fx_api.search_in_timeline()`）→ 直接分页拉这些
   账号的 `/2/profile/{handle}/statuses`，按关键词全词匹配过滤，`source = "timeline_filter"`。

```bash
x-agent-reader x search "openai" --count 10
x-agent-reader x search "白嫖大模型API" --count 10   # Brave/Exa key 存在时 source=web_search_api
x-agent-reader x search "openai model" --from id:12,elonmusk --pages 3 --count 50
```

## 6. 实测过的上游坑（2026-12-24）

- `/2/profile/<handle>` 对纯 handle 有时 404 `User not found`；`/2/profile/id:<数字ID>` 稳定
  200。拿到数字 ID 后优先用 `id:` 形式。
- `/2/profile/{handle}/statuses` 当天多次返回 404 / 500 / 连接被重置，属上游波动；客户端会把
  它当可重试错误轮换代理，仍失败则把最后一次错误原样抛出。
- `/2/status/{id}/quotes` 与 `/2/search` 共用搜索后端，503 时同样抛 `FxSearchUnavailable`。
- `/2/trends` 偶发返回空数组（`timeline_type=trending`, `trends=[]`），重试或换时间即可。
- `/2/typeahead`、`/2/search`、`/2/search/users` 固定 503。
- 用 `Mozilla/5.0 ...` 请求 `api.fxtwitter.com` 会被直接拦；`MyBot/1.0` / 默认 UA 正常 200。

## 7. 写进 CLAUDE.md / 系统提示词

```text
遇到 X 帖子或 X Article 链接，优先用自定义 UA（非 Mozilla）请求
https://api.fxtwitter.com/2/status/<帖子ID> 获取正文与 Article 全文，
不启动浏览器；本地用 `x-agent-reader x status <id|url> --json`。
被限流（403/429）时自动轮换 proxifly 代理池，无需手工切 IP。
```

## 8. Python API

```python
from x_agent_reader.fetchers import fx_api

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

## 9. 测试

```bash
python -m unittest tests.test_fx_api tests.test_proxy_pool -v
```

覆盖：浏览器 UA 自动替换、429 轮换代理并带自定义 UA、404/503 不轮换、Article 渲染与引用
Article、stats 字段、各端点路径/参数、conversation 游标分页、search 三层回退、时间线关键词过滤。
