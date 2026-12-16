# SUPERSET — x-agent-reader 相对 x-reader 的增量

## 基线

`x_agent_reader/` 是 x-reader v0.5.2 的完整源码（重命名 `x_reader` → `x_agent_reader`，CLI 名
`x-agent-reader`，旧 console script 名保留为别名）。x-reader 的九类来源、Evidence Receipt、
CLI / MCP / Web / doctor / 4 个 Agent Skills 原样保留。

## 增量 1：X 全线程引擎 `x_thread`

| 文件 | 作用 |
|---|---|
| `x_agent_reader/fetchers/x_thread.py` | x-post-fetch 的 x_thread 引擎（vendored，1231 行，纯标准库） |
| `x_agent_reader/fetchers/directnet.py` | `--direct-network` 直连传输（x_thread 懒加载） |
| `x_agent_reader/fetchers/x_thread_bridge.py` | `Thread` → `from_twitter()` payload 的桥 |

x-reader 自己的 twitter fetcher 只读单帖（oEmbed → FxTwitter → Article/Jina → Playwright，
`twitter.py` 的 `_fetch_via_*`）。x-agent-reader 在它旁边加一条独立的 `x_thread` 读取层：

```
x-agent-reader thread <x-status-url | post-id> [--json] [--media] [--direct-network]
```

- 上溯到 thread 根（`in_reply_to` 链），下展作者的 self-reply 链（页面候选 ID 续跳）
- `replies`：他人回复（公开页可见的下限）
- `quoted`：递归引用帖
- note 长文：`note_full_text()` 从页面 HTML 恢复全文
- X Article 全文：`article_full_text()` + 代码块 `article_code_blocks()`
- `--media`：照片附件下载（`MEDIA_ENABLED`，`MEDIA_MAX_FILES=20`、`MEDIA_MAX_BYTES=20MB`）
- 诊断：`diagnostics = {chain_ok, start_included, uncompleted_longform, ...}`

## 增量 2：Evidence Receipt 的 thread 覆盖

`x_agent_reader/evidence.py`：

- `_VERIFIED_X_METHODS` 增加 `"x_thread"`
- `classify_payload()` 的 twitter 分支增加：
  - `thread_status == "read"` → `components["thread"] = PASS`（整条 thread 已读，无 gap）
  - `thread_status == "partial"` → `components["thread"] = PARTIAL`, `thread_continuation_partial`
  - 老 `thread_marker is True` 分支不变（保持原 x-reader 行为）
  - `article_status == "read"` → `components["article_body"] = PASS`

`x_agent_reader/schema.py` 的 `from_twitter()` extra 新增并透传：
`thread_status`、`thread_posts`、`thread_ancestors`、`thread_replies`、
`thread_quoted`、`thread_root_id`、`thread_diagnostics`。

## 增量 3：入口

| 入口 | 调法 |
|---|---|
| CLI | `x-agent-reader thread <url|id> [--json] [--media] [--direct-network]` |
| MCP | `read_x_thread(url)` |
| Python | `UniversalReader.read_thread(url)` |
| 桥 | `x_agent_reader.fetchers.x_thread_bridge.read_thread_sync(url)` |

## 增量 4：帖子数据分析（`x-agent-reader analyze`）

`x_agent_reader/analytics.py` 纯函数读 `x_thread.to_json()` 的 dict，不额外联网：

- `analyze_thread(thread_json, top=10) -> dict`：
  - `stats`：thread_posts / thread_likes_total / thread_likes_avg / thread_likes_max；
    replies_visible / reply_authors / replies_likes_total / replies_likes_avg / replies_likes_max；
    nested_replies / reply_depth_max / quoted_posts / excluded
  - `top_replies`（评论点赞榜）、`top_replies_by_replies`（评论回复榜）、`top_posts`、`top_reply_authors`、`notes`
- `format_analysis(report)`：中文文本报告
- CLI: `x-agent-reader analyze <x-status-url|post-id> [--json] [--top N] [--direct-network]`
- MCP `analyze_x_thread(url)`；Python `UniversalReader.analyze_x_thread(url)`
- `x_thread.to_json()` 的 replies 现在保留 `favorite_count`（原来 `shape(p, fav=False)` 丢掉了）→ 评论能按赞排名
- `tests/test_analytics.py`

## 测试

`tests/test_x_thread_integration.py`（8 个）：

- `is_status_url` 识别 status URL / twitter.com / 裸 post id / 非 status
- `from_twitter()` 透传 thread 字段
- thread 读完 → receipt `PASS`、`components.thread == PASS`
- thread 部分 → `PARTIAL`、`components.thread == PARTIAL`
- 老 `thread_marker` 语义不变
- bridge 对 Thread 对象映射（mock build/to_json/render）
- CLI `--help` 有 thread 命令
- `UniversalReader.read_thread` 存在
