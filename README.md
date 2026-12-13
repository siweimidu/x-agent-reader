# x-agent-reader

**免浏览器、免登录、免 API key 读取 X（Twitter）帖子的 Agent 技能。**

给一个 `x.com` / `twitter.com` 的帖子链接（或纯 post id），它把一条帖子连同上下文一次读全：正文、作者自己的完整 thread、他人的回复、引用帖、note 长文、以及 X Article 全文（可选下载配图）。

引擎是**纯 Python 标准库单文件**，无第三方依赖、无需浏览器自动化，也没有登录/cookies/API key。适合任何能跑命令的 Agent（DSH / DeepSeek Harness、Claude Code、Codex、OpenCode……）或直接当 CLI 用。

---

## 它能做什么

| 能力 | 说明 |
|---|---|
| 单帖正文 | 一条帖子说了什么 |
| 完整 thread | 沿作者的自回复链展平整条长贴 |
| 他人回复 | 把「别人怎么回」和「作者自己说什么」分开列 |
| 引用帖 | 递归读取被引用的帖子 |
| note 长文 | 从页面 HTML 恢复 note 全文，展开 t.co 短链 |
| X Article 全文 | 长文形式的 Article 也能取到完整正文（含标题、代码块） |
| 配图下载 | `--media` 下载照片附件到本地（视频/GIF 暂不支持） |
| 点赞数 | 通过 syndication 接口顺带给出 `favorite_count` |
| 结构化输出 | `--json` 输出 JSON，便于二次处理 |

## 工作原理

引擎只走 HTTPS，不加载浏览器：

- `cdn.syndication.twimg.com/tweet-result` —— 取帖子正文（无鉴权）；
- `x.com` 的 status 页面（未登录 HTML）—— 仅作为 ID 索引和 note-tweet 全文来源，原始 HTML 不外泄。

整条 thread 大约只花两次 TCP 连接，NAT 友好。设置了 `HTTPS_PROXY`/`HTTP_PROXY` 时用显式 CONNECT 隧道；想无视代理直连可用 `--direct-network`（fail-closed，直连失败退出码 4，不会回退代理）。

## 快速开始

```bash
# 直接把技能目录里的引擎当 CLI 跑
export HTTPS_PROXY=http://127.0.0.1:7897     # 需要代理时才设
python3 x-post-fetch/bin/connector/x_thread.py "https://x.com/jack/status/20"
```

输出示例：

```
[x-thread] @jack / 1 posts / root=20 / start=20

1. 20 · 2006-03-21T20:50:14.000Z · fav 324611
just setting up my twttr

[x-thread] replies by others (3):
- ... @lexfridman ... → 20
  @jack Hello from the future
...
```

### 参数

```text
x_thread.py <status-url | post-id> [--json] [--mode thread|post] [--media]
```

| 参数 | 作用 |
|---|---|
| `<url 或 id>` | 标准 status 链接、mirror/oembed 链接，或纯 post id |
| `--mode thread` | 默认，尽量展平整条 thread |
| `--mode post` | 只取单帖，更快；长文可能被截断 |
| `--media` | 下载照片附件并列出本地路径 |
| `--json` | 输出结构化 JSON |

退出码：`0` 成功，`2` 目标非法，`3` 起始帖不可用，`4` 抓取失败。

## 安装

### 装进 DSH（DeepSeek Harness）

把 `x-post-fetch/` 整个文件夹放到 `~/.dsh/skills/` 下即可（Windows：`%USERPROFILE%\.dsh\skills\x-post-fetch`），DSH 会自动识别为技能。或直接跑仓库里的 `install.ps1`：

```powershell
pwsh -File .\install.ps1
```

### 其它 Agent / 纯 CLI

引擎 `x-post-fetch/bin/connector/x_thread.py` 是零依赖的标准库脚本，任何有 Python 3.8+ 的环境都能直接执行，无需安装。把 `x-post-fetch/SKILL.md` 的用法告诉你的 Agent，或直接命令行调用。

## 限制

- 用的是 X **非官方、未文档化**的 syndication 端点，可能随时变更或失效；突然报错优先怀疑上游变动。
- 定位是**读单条帖子**，不做批量采集、不做轮询。
- 未登录页面暴露的回复列表是**下限**（是 floor，不是总数），脚本会在结尾用 `notes` 标注。
- `--mode post` 下超长文可能截断，需要全文用默认的 thread 模式。
- 视频 / GIF 不下载，仅支持照片附件。

## 目录结构

```
x-agent-reader/
├── README.md
├── LICENSE
├── install.ps1
└── x-post-fetch/
    ├── SKILL.md
    └── bin/connector/
        ├── x_thread.py      # 引擎（纯标准库）
        ├── directnet.py     # --direct-network 直连传输（懒加载）
        ├── zone.hosts       # 直连模式的主机名钉定
        ├── CONNECTOR.md     # 完整命令/输出/错误码说明
        └── README.md        # connector 原始说明
```

## 致谢与来源

- 原典 `x-thread`：**nyanshiba**（MIT）。
- 移植与扩展（thread/引用/note、Muse connector 封装）：**Museたん**（nyanshiba 的 partner），仓库 [nyanshiba/muse-tan](https://github.com/nyanshiba/muse-tan)。
- 文章补全回退：**swizardlv**（PR #1）。
- 本仓库把它整理为可独立运行、可安装进 DSH 的技能包。

## 许可

MIT，见 [LICENSE](LICENSE)。
