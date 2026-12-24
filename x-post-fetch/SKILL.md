---
name: x-post-fetch
description: "免浏览器、免登录、免 API key 读 X（Twitter）帖子的助手：给一个 x.com / twitter.com 的 status 链接或纯 post id，取回正文、作者完整 thread、他人回复、引用帖、note 长文和 X Article 全文（可选下载配图）。纯 Python 标准库单文件引擎，走 syndication 公开接口。要按关键词搜 X 帖子，用同一仓库的 x-agent-reader 技能：`x-agent-reader x search \"<关键词>\" --full --json`（fxtwitter API v2，Brave/Exa/Tavily 回退）。当用户贴出 X/Twitter 链接问「这条说了啥 / 完整 thread / 全文 / 回复怎么说」，或直接抓 x.com 页面拿到空页/登录墙/fetch failed 时使用。"
---

# Read X Posts and Threads (no browser)

`x-post-fetch` 用纯 Python 标准库、走 X 的公开 syndication 接口读取一条帖子及其上下文，**不需要浏览器、登录、cookies 或 API key**。引擎就是 `bin/connector/x_thread.py` 一个文件，无第三方依赖。

## 何时用

- 想按关键词**搜 X 帖子**（不是读某一条链接）：走同仓库的 `x-agent-reader` 技能 —— `x-agent-reader x search "<关键词>" --count 10 --full --json`（fxtwitter API v2，`/2/search` 503 时自动走 Brave/Exa/Tavily 搜索回退）。
- 用户贴出 `x.com` / `twitter.com` 的 status 链接，问这条帖子/thread 说了什么、是否拿全了全文。
- 需要读一条帖子下的**回复/评论**、展平一个 **thread**、读**引用帖**、读 **note 长文 / X Article 全文**。
- 直接抓 x.com 页面只拿到 JS 空壳、登录墙或 `fetch failed` 时，用这条路由替代。

## 怎么跑

引擎在本技能目录的 `bin/connector/x_thread.py`。X 属境外站点，需要代理时先给环境变量（示例是 Clash 混合端口 7897，换成你的即可；直连可用的网络则不用设）。

Bash / macOS / Linux：

```bash
export HTTPS_PROXY=http://127.0.0.1:7897   # 需要代理时才设
python3 bin/connector/x_thread.py "https://x.com/user/status/1234567890"
```

Windows PowerShell：

```powershell
$env:HTTPS_PROXY="http://127.0.0.1:7897"   # 需要代理时才设
$env:PYTHONUTF8="1"; $env:PYTHONIOENCODING="utf-8"
python3 .\bin\connector\x_thread.py "https://x.com/user/status/1234567890"
```

参数：

```text
x_thread.py <status-url | post-id> [--json] [--mode thread|post] [--media]
```

- 原样把用户给的 URL 传进去（也接受 mirror / oembed 链接，会自动归一化到标准 status URL）。
- `--mode post`：只要单帖、更快；但要说明长文可能被截断。
- `--media`：把配图（small 变体）下载到 `~/workspace/x-thread-media/<post id>/` 并返回路径。视频/GIF 不支持。图看不清时，从 `--json` 输出里取 `medium_url` 再抓大图。
- `--json`：输出结构化 JSON，便于程序处理。

### 单帖 / X Article 更快的一条路：fxtwitter API v2

仓库 2.2.0 起内置 `x-agent-reader x ...`（见 `docs/FX_API_V2.md`）：

```bash
x-agent-reader x status "<status-url|id>" --json   # 单帖 + X Article 全文 + views/bookmarks
x-agent-reader x thread "<status-url|id>"          # 串文
x-agent-reader x profile "<handle|id:ID>"          # 主页
```

**调用 `api.fxtwitter.com` 必须用自定义 UA（例如 `MyBot/1.0` / 默认 `XAgentReader/2.2 ...`），
浏览器 `Mozilla/5.0 ...` 会被直接拦截。** 每 IP 约 1000 次/分；被限流（403/429/5xx）时客户端
自动轮换 proxifly 免费代理池（`X_AGENT_READER_PROXY_MODE=auto`）。`/2/search` 当前 503，用
`x search <q> --from <handle>` 走时间线关键词过滤。

## 读结果

- 首行 header 给出作者、帖子数、root ID、start ID；**先核对 start ID 与用户给的 URL 一致**再总结。
- 分节别混：编号正文 = 作者自己的 thread；quoted = 被引用的他人原话；start path = 共享帖到 root 之间的其他作者；replies by others = 他人的回应，不算作者主张。
- Article 帖把正文当 article 呈现；标题行和代码块属于正文，用户要全文时不能丢代码块。
- 摘要会自带 gap：结尾若有 `[x-thread] notes:` 行，说明可能缺失，照实转述这个限制，别把它当完整结果。

## 失败处理

- 退出码 3：先核对一次 ID 有没有抄错，然后报「此路由不可用」并提示可换别的读帖路由或浏览器。
- `--direct-network`：忽略环境代理直连 origin（fail-closed，退出码 4 表示直连失败）。这是用户的选择，不要 agent 自作主张开启。
- 别在循环里重试、别扩成批量抓取/polling。一条链接就是一次构建。
- syndication 接口是 X 非官方、未文档化的，可能随时变；突然失败优先怀疑上游变动。

## 装进 DSH（DeepSeek Harness）

把本文件夹 `x-post-fetch/` 整个放到 `~/.dsh/skills/` 下（Windows：`%USERPROFILE%\.dsh\skills\x-post-fetch`），DSH 会自动识别为技能。若该机系统 `python3` 不可用（例如被 uv trampoline 破坏），改用 DSH 自带解释器执行：

```powershell
$py = (Get-ChildItem "$env:USERPROFILE\.dsh\dsh-runtimes" -Recurse -Filter python.exe |
       Where-Object FullName -match 'dependencies\\python\\python.exe' | Select-Object -First 1).FullName
& $py "$env:USERPROFILE\.dsh\skills\x-post-fetch\bin\connector\x_thread.py" "<url>"
```

## 参考

详细命令、输出格式、错误码与限制见 `bin/connector/CONNECTOR.md`。
