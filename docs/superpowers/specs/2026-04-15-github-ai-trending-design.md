# GitHub AI 热榜推送工具 — 设计文档

**日期**: 2026-04-15  
**状态**: 待实现

---

## 1. 目标

每日/每周自动抓取 GitHub 上 AI 领域最热门的前 20 个项目，通过 Claude API 生成中文摘要（项目介绍、优势、工作场景），将报告推送到飞书 Webhook 机器人。

---

## 2. 架构

```
github-ai-trending/
├── config.yaml                  # 配置文件（Token、URL、参数）
├── main.py                      # CLI 入口：--mode daily/weekly/both
├── fetchers/
│   ├── __init__.py
│   ├── trending.py              # 抓取 GitHub Trending 页面（日/周）
│   ├── star_increment.py        # Star 增量排名（Search API + 本地快照对比）
│   └── star_total.py            # 总 Star 排名（Search API sort=stars）
├── summarizer/
│   └── claude_summarizer.py     # 调用 Claude API 生成项目中文摘要
├── report/
│   └── builder.py               # 组装三段报告，生成飞书卡片 JSON
├── notifier/
│   └── feishu_webhook.py        # POST 到飞书 Webhook
├── storage/
│   └── snapshots/               # 本地 JSON 快照，用于增量计算
└── scheduler/
    └── cron_setup.sh            # 输出 crontab 配置到 stdout
```

---

## 3. 数据获取

### 3.1 GitHub Trending（trending.py）

- **数据源**: 抓取 `https://github.com/trending?since={daily|weekly}`
- **筛选**: 项目描述或 topics 包含 AI 相关关键词（`ai`, `llm`, `machine-learning`, `deep-learning`, `gpt`, `transformer`, `diffusion`, `agent` 等）
- **取前 20 条**，字段：repo 全名、描述、今日/本周 Star 新增、总 Star、语言、URL
- **工具**: `requests` + `BeautifulSoup4`

### 3.2 Star 增量排名（star_increment.py）

- **数据源**: GitHub Search API
  - `GET /search/repositories?q=topic:ai&sort=stars&order=desc&per_page=100`
  - 额外查询：`topic:llm`, `topic:machine-learning`，合并去重
- **增量计算**: 每次运行后将所有项目的当前 Star 数保存到 `storage/snapshots/stars_<date>.json`；下次运行时与最近快照对比，算出增量，按增量降序取前 20
- **字段**: repo 全名、描述、Star 增量、当前总 Star、URL

### 3.3 总 Star 排名（star_total.py）

- **数据源**: GitHub Search API，`q=topic:ai sort=stars`，合并多个 topic 后去重
- **取前 20 条**，字段同上

---

## 4. Claude 摘要生成（claude_summarizer.py）

每个项目调用一次 Claude API，基于以下输入生成摘要：

**输入**:
- 项目名称、描述
- README 前 2000 字（通过 `GET /repos/{owner}/{repo}/readme` + Base64 解码获取）
- topics 标签

**Prompt 模板**:
```
你是一个技术分析师。根据以下 GitHub 项目信息，用中文生成一段简洁的项目摘要（不超过 150 字），包含三个方面：
1. 这个项目是做什么的（核心功能）
2. 主要优势是什么
3. 能用到工作中哪些场景

项目名称：{name}
项目描述：{description}
README 摘录：{readme_excerpt}
```

**输出**: 纯中文文本，150 字以内  
**模型**: `claude-haiku-4-5-20251001`（速度快、成本低，适合批量摘要）  
**并发**: 使用 `asyncio` + `anthropic.AsyncAnthropic`，最多 5 并发，避免限速  
**缓存**: 摘要结果缓存到 `storage/summaries/<repo_full_name_hash>.json`，同一项目 24h 内不重复调用

---

## 5. 报告格式（builder.py）

飞书卡片消息（`interactive` 类型），分三个 section：

```
📊 GitHub AI 热榜 · 2026/04/15 日报

━━━ 🔥 Trending 榜（今日） ━━━
1. openai/openai-python  ⭐ +2.1k  🐍 Python
   🔗 https://github.com/openai/openai-python
   📝 官方 Python SDK，支持所有 OpenAI API。优势在于类型安全和异步支持。
      适用场景：集成 GPT 接口、构建 AI 应用后端、快速原型开发。

2. ...（共 20 条）

━━━ 📈 Star 增量榜（近 24h） ━━━
（同格式）

━━━ 🏆 总 Star 榜 ━━━
（同格式）
```

**注意**：飞书单条消息有 30KB 限制。若超限，自动拆分为多条消息分段发送（Trending/增量/总榜各一条）。

---

## 6. 飞书推送（feishu_webhook.py）

- **方式**: HTTP POST 到 Webhook URL
- **消息类型**: `interactive`（卡片消息，支持格式化）
- **错误处理**: 推送失败最多重试 3 次（指数退避），失败后记录日志但不中断程序
- **Webhook URL**: 从 `config.yaml` 读取

---

## 7. 配置文件（config.yaml）

```yaml
github:
  token: "ghp_xxxx"                    # GitHub Personal Access Token
  ai_topics:
    - ai
    - llm
    - machine-learning
    - deep-learning
    - agent
    - diffusion

claude:
  api_key: "sk-ant-xxxx"              # Anthropic API Key
  model: "claude-haiku-4-5-20251001"
  max_concurrent: 5
  summary_cache_ttl_hours: 24

feishu:
  webhook_url: "https://open.feishu.cn/open-apis/bot/v2/hook/xxxx"

report:
  top_n: 20                            # 每榜取前 N 名
  readme_excerpt_chars: 2000           # README 截取字数

schedule:
  daily_cron: "0 9 * * *"             # 每天 09:00
  weekly_cron: "0 9 * * 1"            # 每周一 09:00
```

---

## 8. 定时任务（cron_setup.sh）

运行 `bash scheduler/cron_setup.sh` 自动将以下两条 cron 加入 crontab：

```
0 9 * * *   cd /path/to/github-ai-trending && python3 main.py --mode daily  >> logs/daily.log 2>&1
0 9 * * 1   cd /path/to/github-ai-trending && python3 main.py --mode weekly >> logs/weekly.log 2>&1
```

---

## 9. 依赖

```
requests
beautifulsoup4
anthropic
pyyaml
```

Python 3.10+，无需数据库，无需后台服务。

---

## 10. 错误处理策略

| 场景 | 处理方式 |
|------|---------|
| GitHub API 限速（403/429） | 等待 60s 后重试，最多 3 次 |
| README 获取失败 | 仅用描述和 topics 生成摘要 |
| Claude API 超时 | 跳过该项目摘要，填入「摘要生成失败」 |
| 飞书推送失败 | 重试 3 次，失败写本地日志 |
| 消息超 30KB | 自动拆分为 3 条分段推送 |

---

## 11. 不在范围内

- Web UI / 管理界面
- 数据库存储历史数据
- 多群推送
- 用户订阅管理
