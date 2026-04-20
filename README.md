# GitHub AI Trending

自动追踪 GitHub AI 领域热门项目，每日推送精选报告到飞书。

## 功能

- **趋势抓取**: GitHub Trending 页面 + Star 增量分析
- **AI 相关性过滤**: LLM 判断项目是否真正与 AI 相关
- **智能摘要**: 调用 Claude API 为每个项目生成中文摘要
- **知识推荐**: 评分筛选高质量 AI 知识内容每日推送
- **飞书推送**: 格式化卡片消息推送到群聊或私信
- **去重追踪**: 已推送项目自动标记「连续上榜」

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置

复制配置模板并填写你的 token：

```bash
cp config.example.yaml config.yaml
# 编辑 config.yaml 填写 GitHub token、Claude API key、飞书 Webhook 等
```

### 3. 运行

```bash
# 单次执行（推送日报）
python main.py --report daily

# 单次执行（推送周报）
python main.py --report weekly

# 只打印不发送（调试）
python main.py --report daily --dry-run

# 启动定时调度
python main.py --schedule
```

## 配置说明

参考 `config.example.yaml`：

| 字段 | 说明 |
|------|------|
| `github.token` | GitHub Personal Access Token（提升 API 限速） |
| `claude.api_key` | Claude / OpenAI 兼容 API Key |
| `claude.base_url` | API 地址，默认指向 Anthropic 官方 |
| `feishu.webhook_url` | 飞书机器人 Webhook 地址 |
| `feishu.targets` | 推送目标列表（支持群聊 chat_id 和私信 open_id） |
| `report.top_n` | 每次报告展示项目数量 |
| `knowledge.push_n` | 知识推荐每日推送条数 |

## 项目结构

```
├── main.py                  # 主入口 CLI
├── config.yaml              # 本地配置（不提交）
├── config.example.yaml      # 配置模板
├── fetchers/
│   ├── trending.py          # GitHub Trending 抓取
│   ├── star_total.py        # Star 总量排行
│   ├── star_increment.py    # Star 增量计算
│   └── ai_knowledge.py      # AI 知识内容抓取
├── summarizer/
│   ├── claude_summarizer.py # Claude 摘要生成
│   ├── relevance_filter.py  # AI 相关性过滤
│   └── knowledge_scorer.py  # 知识内容评分
├── storage/
│   ├── tracker.py           # 项目追踪（去重/上榜次数）
│   └── knowledge_tracker.py # 知识推送去重
├── report/
│   └── builder.py           # 飞书卡片报告构建
├── notifier/                # 飞书消息发送
└── scheduler/               # 定时任务调度
```

## 运行时数据

以下目录/文件为运行时产生，不纳入版本控制：

- `config.yaml` — 含密钥，绝不提交
- `storage/snapshots/` — Star 历史快照
- `storage/summaries/` — Claude 摘要缓存
- `storage/seen_projects.json` — 已推送项目记录
- `logs/` — 运行日志

## License

MIT
