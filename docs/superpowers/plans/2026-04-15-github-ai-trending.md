# GitHub AI 热榜推送工具 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 每日/每周自动抓取 GitHub AI 热门项目前 20 名（Trending/增量/总榜三榜），调用 Claude API 生成中文摘要，推送到飞书 Webhook 机器人。

**Architecture:** Python 脚本工具，fetchers 模块负责三路数据获取，summarizer 模块调用 Claude API 生成摘要并缓存，report/builder 组装飞书卡片消息，notifier 推送到 Webhook，main.py 作为 CLI 入口，cron 定时驱动。

**Tech Stack:** Python 3.10+, requests, beautifulsoup4, anthropic, pyyaml

---

## 文件结构

```
github-ai-trending/
├── config.yaml                       # 配置（Token/Webhook/模型参数）
├── config.example.yaml               # 配置示例（不含敏感信息）
├── main.py                           # CLI 入口 --mode daily/weekly/both
├── requirements.txt                  # 依赖声明
├── fetchers/
│   ├── __init__.py
│   ├── trending.py                   # GitHub Trending 页面抓取
│   ├── star_increment.py             # Star 增量排名（Search API + 快照）
│   └── star_total.py                 # 总 Star 排名（Search API）
├── summarizer/
│   ├── __init__.py
│   └── claude_summarizer.py          # Claude API 批量摘要 + 本地缓存
├── report/
│   ├── __init__.py
│   └── builder.py                    # 组装飞书卡片 JSON
├── notifier/
│   ├── __init__.py
│   └── feishu_webhook.py             # POST 到飞书 Webhook，含重试
├── storage/
│   ├── snapshots/                    # Star 快照 JSON（由 star_increment.py 写入）
│   └── summaries/                    # 摘要缓存 JSON（由 claude_summarizer.py 写入）
├── logs/                             # 运行日志
├── scheduler/
│   └── cron_setup.sh                 # 自动写入 crontab
└── tests/
    ├── test_trending.py
    ├── test_star_increment.py
    ├── test_star_total.py
    ├── test_claude_summarizer.py
    ├── test_builder.py
    └── test_feishu_webhook.py
```

---

## Task 1: 项目脚手架 + 配置加载

**Files:**
- Create: `requirements.txt`
- Create: `config.example.yaml`
- Create: `config.yaml`（本地，不提交）
- Create: `fetchers/__init__.py`
- Create: `summarizer/__init__.py`
- Create: `report/__init__.py`
- Create: `notifier/__init__.py`
- Create: `storage/snapshots/.gitkeep`
- Create: `storage/summaries/.gitkeep`
- Create: `logs/.gitkeep`
- Create: `.gitignore`
- Create: `tests/__init__.py`

- [ ] **Step 1: 创建目录结构**

```bash
cd /home/dulian/disk/tools/github-ai-trending
mkdir -p fetchers summarizer report notifier storage/snapshots storage/summaries logs scheduler tests
touch fetchers/__init__.py summarizer/__init__.py report/__init__.py notifier/__init__.py tests/__init__.py
touch storage/snapshots/.gitkeep storage/summaries/.gitkeep logs/.gitkeep
```

- [ ] **Step 2: 写 requirements.txt**

```
requests==2.31.0
beautifulsoup4==4.12.3
anthropic==0.25.0
pyyaml==6.0.1
```

- [ ] **Step 3: 写 config.example.yaml**

```yaml
github:
  token: "ghp_your_token_here"
  ai_topics:
    - ai
    - llm
    - machine-learning
    - deep-learning
    - agent
    - diffusion

claude:
  api_key: "sk-ant-your_key_here"
  model: "claude-haiku-4-5-20251001"
  max_concurrent: 5
  summary_cache_ttl_hours: 24

feishu:
  webhook_url: "https://open.feishu.cn/open-apis/bot/v2/hook/your_hook_id"

report:
  top_n: 20
  readme_excerpt_chars: 2000

schedule:
  daily_cron: "0 9 * * *"
  weekly_cron: "0 9 * * 1"
```

- [ ] **Step 4: 复制为 config.yaml 并填入真实 Token**

```bash
cp config.example.yaml config.yaml
# 手动编辑 config.yaml，填入 GitHub Token、Claude API Key、飞书 Webhook URL
```

- [ ] **Step 5: 写 .gitignore**

```
config.yaml
storage/snapshots/*.json
storage/summaries/*.json
logs/*.log
__pycache__/
*.pyc
.venv/
```

- [ ] **Step 6: 安装依赖**

```bash
cd /home/dulian/disk/tools/github-ai-trending
pip3 install -r requirements.txt
```

Expected: 所有包安装成功，无报错。

- [ ] **Step 7: Commit**

```bash
git init
git add requirements.txt config.example.yaml .gitignore fetchers/__init__.py summarizer/__init__.py report/__init__.py notifier/__init__.py tests/__init__.py storage/snapshots/.gitkeep storage/summaries/.gitkeep logs/.gitkeep
git commit -m "chore: init project scaffold"
```

---

## Task 2: 配置加载模块

**Files:**
- Create: `config_loader.py`
- Test: `tests/test_config_loader.py`

- [ ] **Step 1: 写失败测试**

新建 `tests/test_config_loader.py`：

```python
import pytest
import os
import tempfile
import yaml
from config_loader import load_config

def test_load_config_returns_dict():
    cfg = {
        "github": {"token": "test_token", "ai_topics": ["ai"]},
        "claude": {"api_key": "test_key", "model": "claude-haiku-4-5-20251001",
                   "max_concurrent": 5, "summary_cache_ttl_hours": 24},
        "feishu": {"webhook_url": "https://example.com/hook"},
        "report": {"top_n": 20, "readme_excerpt_chars": 2000},
        "schedule": {"daily_cron": "0 9 * * *", "weekly_cron": "0 9 * * 1"},
    }
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
        yaml.dump(cfg, f)
        tmp_path = f.name
    try:
        result = load_config(tmp_path)
        assert result["github"]["token"] == "test_token"
        assert result["claude"]["model"] == "claude-haiku-4-5-20251001"
        assert result["report"]["top_n"] == 20
    finally:
        os.unlink(tmp_path)

def test_load_config_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_config("/nonexistent/path/config.yaml")
```

- [ ] **Step 2: 运行确认失败**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python3 -m pytest tests/test_config_loader.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'config_loader'`

- [ ] **Step 3: 实现 config_loader.py**

```python
import yaml
from pathlib import Path


def load_config(path: str = "config.yaml") -> dict:
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)
```

- [ ] **Step 4: 运行确认通过**

```bash
python3 -m pytest tests/test_config_loader.py -v
```

Expected: PASSED (2 tests)

- [ ] **Step 5: Commit**

```bash
git add config_loader.py tests/test_config_loader.py
git commit -m "feat: add config loader"
```

---

## Task 3: GitHub Trending 抓取模块

**Files:**
- Create: `fetchers/trending.py`
- Test: `tests/test_trending.py`

- [ ] **Step 1: 写失败测试**

新建 `tests/test_trending.py`：

```python
import pytest
from unittest.mock import patch, MagicMock
from fetchers.trending import fetch_trending

MOCK_HTML = """
<html><body>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/openai/openai-python">openai / <strong>openai-python</strong></a>
  </h2>
  <p class="col-9 color-fg-muted my-1 pr-4">The official Python library for the OpenAI API</p>
  <span class="d-inline-block float-sm-right">
    <a class="Link--muted d-inline-block mr-3" href="/openai/openai-python/stargazers">
      <svg></svg> 12,345
    </a>
  </span>
  <span class="d-inline-block float-sm-right">
    <span itemprop="programmingLanguage">Python</span>
  </span>
  <span class="float-sm-right">
    <svg></svg>
    1,234 stars today
  </span>
</article>
</body></html>
"""

def test_fetch_trending_returns_list():
    with patch("fetchers.trending.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = MOCK_HTML
        mock_get.return_value = mock_resp
        results = fetch_trending(since="daily", github_token="test_token")
    assert isinstance(results, list)

def test_fetch_trending_item_fields():
    with patch("fetchers.trending.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = MOCK_HTML
        mock_get.return_value = mock_resp
        results = fetch_trending(since="daily", github_token="test_token")
    if results:
        item = results[0]
        assert "full_name" in item
        assert "description" in item
        assert "url" in item
        assert "stars_increment" in item
        assert "total_stars" in item
        assert "language" in item
```

- [ ] **Step 2: 运行确认失败**

```bash
python3 -m pytest tests/test_trending.py -v
```

Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 fetchers/trending.py**

```python
import logging
import re
import time
import requests
from bs4 import BeautifulSoup
from typing import List, Dict

logger = logging.getLogger(__name__)

AI_KEYWORDS = {
    "ai", "llm", "machine-learning", "deep-learning", "gpt",
    "transformer", "diffusion", "agent", "neural", "ml",
    "artificial-intelligence", "language-model", "nlp"
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
}


def _parse_star_count(text: str) -> int:
    text = text.replace(",", "").strip()
    m = re.search(r"([\d]+)", text)
    return int(m.group(1)) if m else 0


def _is_ai_related(description: str, full_name: str) -> bool:
    combined = (description + " " + full_name).lower()
    return any(kw in combined for kw in AI_KEYWORDS)


def fetch_trending(since: str = "daily", github_token: str = "", top_n: int = 20) -> List[Dict]:
    """
    抓取 GitHub Trending 页面，筛选 AI 相关项目，返回前 top_n 条。
    since: "daily" | "weekly"
    """
    url = f"https://github.com/trending?since={since}"
    headers = dict(HEADERS)
    if github_token:
        headers["Authorization"] = f"token {github_token}"

    try:
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Failed to fetch trending: {e}")
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    results = []

    for article in soup.select("article.Box-row"):
        # 项目名称
        name_tag = article.select_one("h2 a")
        if not name_tag:
            continue
        full_name = name_tag.get("href", "").strip("/")
        if not full_name or "/" not in full_name:
            continue

        # 描述
        desc_tag = article.select_one("p")
        description = desc_tag.get_text(strip=True) if desc_tag else ""

        # AI 关键词过滤
        if not _is_ai_related(description, full_name):
            continue

        # 总 Star
        total_stars = 0
        star_tag = article.select_one("a[href$='/stargazers']")
        if star_tag:
            total_stars = _parse_star_count(star_tag.get_text())

        # 今日/本周新增 Star
        stars_increment = 0
        for span in article.select("span"):
            text = span.get_text(strip=True)
            if "stars today" in text or "stars this week" in text:
                stars_increment = _parse_star_count(text)
                break

        # 语言
        lang_tag = article.select_one("[itemprop='programmingLanguage']")
        language = lang_tag.get_text(strip=True) if lang_tag else ""

        results.append({
            "full_name": full_name,
            "description": description,
            "url": f"https://github.com/{full_name}",
            "stars_increment": stars_increment,
            "total_stars": total_stars,
            "language": language,
        })

        if len(results) >= top_n:
            break

    return results
```

- [ ] **Step 4: 运行确认通过**

```bash
python3 -m pytest tests/test_trending.py -v
```

Expected: PASSED (2 tests)

- [ ] **Step 5: Commit**

```bash
git add fetchers/trending.py tests/test_trending.py
git commit -m "feat: add GitHub Trending fetcher"
```

---

## Task 4: Star 总榜 + 增量榜模块

**Files:**
- Create: `fetchers/star_total.py`
- Create: `fetchers/star_increment.py`
- Test: `tests/test_star_increment.py`
- Test: `tests/test_star_total.py`

- [ ] **Step 1: 写 star_total.py 失败测试**

新建 `tests/test_star_total.py`：

```python
import pytest
from unittest.mock import patch, MagicMock
from fetchers.star_total import fetch_star_total

MOCK_SEARCH_RESP = {
    "items": [
        {
            "full_name": "huggingface/transformers",
            "description": "Transformers: State-of-the-art ML",
            "html_url": "https://github.com/huggingface/transformers",
            "stargazers_count": 120000,
            "language": "Python",
            "topics": ["machine-learning", "nlp"],
        }
    ]
}

def test_fetch_star_total_returns_list():
    with patch("fetchers.star_total.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = MOCK_SEARCH_RESP
        mock_get.return_value = mock_resp
        results = fetch_star_total(github_token="test", top_n=20, ai_topics=["ai"])
    assert isinstance(results, list)

def test_fetch_star_total_item_fields():
    with patch("fetchers.star_total.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = MOCK_SEARCH_RESP
        mock_get.return_value = mock_resp
        results = fetch_star_total(github_token="test", top_n=20, ai_topics=["ai"])
    if results:
        item = results[0]
        assert "full_name" in item
        assert "description" in item
        assert "url" in item
        assert "total_stars" in item
```

- [ ] **Step 2: 写 star_increment.py 失败测试**

新建 `tests/test_star_increment.py`：

```python
import pytest
import json
import os
import tempfile
from unittest.mock import patch, MagicMock
from fetchers.star_increment import fetch_star_increment, save_snapshot, load_latest_snapshot

MOCK_ITEMS = [
    {"full_name": "openai/openai-python", "description": "OpenAI Python SDK",
     "html_url": "https://github.com/openai/openai-python",
     "stargazers_count": 20000, "language": "Python", "topics": ["ai"]},
    {"full_name": "huggingface/transformers", "description": "Transformers",
     "html_url": "https://github.com/huggingface/transformers",
     "stargazers_count": 120000, "language": "Python", "topics": ["nlp"]},
]

def test_save_and_load_snapshot():
    with tempfile.TemporaryDirectory() as tmpdir:
        save_snapshot({"openai/openai-python": 20000}, tmpdir)
        data = load_latest_snapshot(tmpdir)
    assert data == {"openai/openai-python": 20000}

def test_fetch_star_increment_no_prior_snapshot():
    with tempfile.TemporaryDirectory() as tmpdir:
        with patch("fetchers.star_increment.requests.get") as mock_get:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"items": MOCK_ITEMS}
            mock_get.return_value = mock_resp
            results = fetch_star_increment(
                github_token="test", top_n=20,
                ai_topics=["ai"], snapshots_dir=tmpdir
            )
    # 没有快照时增量 = 0，仍返回列表
    assert isinstance(results, list)
    for item in results:
        assert "stars_increment" in item
        assert item["stars_increment"] == 0
```

- [ ] **Step 3: 运行确认失败**

```bash
python3 -m pytest tests/test_star_total.py tests/test_star_increment.py -v
```

Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 4: 实现 fetchers/star_total.py**

```python
import logging
import time
import requests
from typing import List, Dict

logger = logging.getLogger(__name__)

HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def _search_repos(query: str, token: str, per_page: int = 100) -> List[Dict]:
    headers = dict(HEADERS)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = "https://api.github.com/search/repositories"
    params = {"q": query, "sort": "stars", "order": "desc", "per_page": per_page}
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=15)
            if resp.status_code == 403 or resp.status_code == 429:
                logger.warning(f"Rate limited, waiting 60s (attempt {attempt+1})")
                time.sleep(60)
                continue
            resp.raise_for_status()
            return resp.json().get("items", [])
        except requests.RequestException as e:
            logger.error(f"Search API error: {e}")
            if attempt < 2:
                time.sleep(5)
    return []


def fetch_star_total(github_token: str, top_n: int, ai_topics: List[str]) -> List[Dict]:
    """查询多个 AI topic，合并去重，按总 Star 降序取前 top_n。"""
    seen = set()
    all_items = []
    for topic in ai_topics[:4]:  # 最多查 4 个 topic，避免限速
        items = _search_repos(f"topic:{topic}", github_token)
        for item in items:
            fn = item["full_name"]
            if fn not in seen:
                seen.add(fn)
                all_items.append({
                    "full_name": fn,
                    "description": item.get("description") or "",
                    "url": item["html_url"],
                    "total_stars": item["stargazers_count"],
                    "language": item.get("language") or "",
                    "topics": item.get("topics", []),
                })
        time.sleep(1)  # 避免触发限速

    all_items.sort(key=lambda x: x["total_stars"], reverse=True)
    return all_items[:top_n]
```

- [ ] **Step 5: 实现 fetchers/star_increment.py**

```python
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import requests

from fetchers.star_total import _search_repos

logger = logging.getLogger(__name__)


def save_snapshot(stars_map: Dict[str, int], snapshots_dir: str) -> None:
    """将 {full_name: star_count} 保存为带日期的快照文件。"""
    path = Path(snapshots_dir)
    path.mkdir(parents=True, exist_ok=True)
    filename = path / f"stars_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(stars_map, f)


def load_latest_snapshot(snapshots_dir: str) -> Dict[str, int]:
    """加载最新快照，若无则返回空字典。"""
    path = Path(snapshots_dir)
    if not path.exists():
        return {}
    files = sorted(path.glob("stars_*.json"))
    if not files:
        return {}
    with open(files[-1], "r", encoding="utf-8") as f:
        return json.load(f)


def fetch_star_increment(
    github_token: str,
    top_n: int,
    ai_topics: List[str],
    snapshots_dir: str = "storage/snapshots",
) -> List[Dict]:
    """
    抓取当前 Star 数，与最新快照对比得出增量，保存新快照，按增量降序返回前 top_n。
    """
    seen = set()
    all_items = []
    for topic in ai_topics[:4]:
        items = _search_repos(f"topic:{topic}", github_token)
        for item in items:
            fn = item["full_name"]
            if fn not in seen:
                seen.add(fn)
                all_items.append({
                    "full_name": fn,
                    "description": item.get("description") or "",
                    "url": item["html_url"],
                    "total_stars": item["stargazers_count"],
                    "language": item.get("language") or "",
                    "topics": item.get("topics", []),
                })
        time.sleep(1)

    # 计算增量
    prior = load_latest_snapshot(snapshots_dir)
    current_map = {item["full_name"]: item["total_stars"] for item in all_items}

    for item in all_items:
        fn = item["full_name"]
        prev = prior.get(fn, item["total_stars"])  # 无历史则增量 = 0
        item["stars_increment"] = item["total_stars"] - prev

    # 保存新快照
    save_snapshot(current_map, snapshots_dir)

    all_items.sort(key=lambda x: x["stars_increment"], reverse=True)
    return all_items[:top_n]
```

- [ ] **Step 6: 运行确认通过**

```bash
python3 -m pytest tests/test_star_total.py tests/test_star_increment.py -v
```

Expected: PASSED (4 tests)

- [ ] **Step 7: Commit**

```bash
git add fetchers/star_total.py fetchers/star_increment.py tests/test_star_total.py tests/test_star_increment.py
git commit -m "feat: add star total and star increment fetchers"
```

---

## Task 5: Claude 摘要生成模块

**Files:**
- Create: `summarizer/claude_summarizer.py`
- Test: `tests/test_claude_summarizer.py`

- [ ] **Step 1: 写失败测试**

新建 `tests/test_claude_summarizer.py`：

```python
import pytest
import json
import os
import tempfile
from unittest.mock import patch, MagicMock, AsyncMock
from summarizer.claude_summarizer import summarize_projects, _get_readme

PROJECTS = [
    {
        "full_name": "huggingface/transformers",
        "description": "State-of-the-art ML",
        "url": "https://github.com/huggingface/transformers",
        "total_stars": 120000,
        "language": "Python",
        "topics": ["nlp", "machine-learning"],
    }
]

def test_get_readme_returns_string():
    with patch("summarizer.claude_summarizer.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        import base64
        mock_resp.json.return_value = {
            "content": base64.b64encode(b"# Hello World\nThis is a test readme.").decode()
        }
        mock_get.return_value = mock_resp
        result = _get_readme("huggingface/transformers", "test_token", max_chars=2000)
    assert isinstance(result, str)
    assert "Hello World" in result

def test_summarize_projects_returns_summaries():
    mock_client = MagicMock()
    mock_message = MagicMock()
    mock_message.content = [MagicMock(text="这是一个自然语言处理库，优势是支持多种模型，适用于文本分析场景。")]
    mock_client.messages.create = MagicMock(return_value=mock_message)

    with tempfile.TemporaryDirectory() as tmpdir:
        with patch("summarizer.claude_summarizer.anthropic.Anthropic", return_value=mock_client):
            with patch("summarizer.claude_summarizer._get_readme", return_value="readme text"):
                results = summarize_projects(
                    projects=PROJECTS,
                    api_key="test_key",
                    model="claude-haiku-4-5-20251001",
                    github_token="test_token",
                    max_concurrent=1,
                    cache_ttl_hours=24,
                    summaries_dir=tmpdir,
                    readme_excerpt_chars=2000,
                )
    assert len(results) == 1
    assert "summary" in results[0]
    assert len(results[0]["summary"]) > 0
```

- [ ] **Step 2: 运行确认失败**

```bash
python3 -m pytest tests/test_claude_summarizer.py -v
```

Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 summarizer/claude_summarizer.py**

```python
import base64
import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List

import anthropic
import requests

logger = logging.getLogger(__name__)

SUMMARY_PROMPT = """你是一个技术分析师。根据以下 GitHub 项目信息，用中文生成一段简洁的项目摘要（不超过 150 字），包含三个方面：
1. 这个项目是做什么的（核心功能）
2. 主要优势是什么
3. 能用到工作中哪些场景

项目名称：{name}
项目描述：{description}
README 摘录：{readme_excerpt}

请直接输出摘要内容，不要加任何前缀。"""


def _get_readme(full_name: str, github_token: str, max_chars: int = 2000) -> str:
    url = f"https://api.github.com/repos/{full_name}/readme"
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"
    try:
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code == 404:
            return ""
        resp.raise_for_status()
        content = base64.b64decode(resp.json().get("content", "")).decode("utf-8", errors="ignore")
        return content[:max_chars]
    except Exception as e:
        logger.warning(f"Failed to fetch README for {full_name}: {e}")
        return ""


def _cache_path(full_name: str, summaries_dir: str) -> Path:
    key = hashlib.md5(full_name.encode()).hexdigest()
    return Path(summaries_dir) / f"{key}.json"


def _load_cached_summary(full_name: str, summaries_dir: str, ttl_hours: int) -> str | None:
    path = _cache_path(full_name, summaries_dir)
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    cached_at = datetime.fromisoformat(data["cached_at"])
    if datetime.now() - cached_at > timedelta(hours=ttl_hours):
        return None
    return data["summary"]


def _save_cached_summary(full_name: str, summary: str, summaries_dir: str) -> None:
    Path(summaries_dir).mkdir(parents=True, exist_ok=True)
    path = _cache_path(full_name, summaries_dir)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"full_name": full_name, "summary": summary,
                   "cached_at": datetime.now().isoformat()}, f, ensure_ascii=False)


def _generate_summary(
    project: Dict,
    client: anthropic.Anthropic,
    model: str,
    github_token: str,
    readme_excerpt_chars: int,
) -> str:
    readme = _get_readme(project["full_name"], github_token, readme_excerpt_chars)
    prompt = SUMMARY_PROMPT.format(
        name=project["full_name"],
        description=project.get("description", ""),
        readme_excerpt=readme or "（无 README）",
    )
    try:
        message = client.messages.create(
            model=model,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text.strip()
    except Exception as e:
        logger.error(f"Claude API error for {project['full_name']}: {e}")
        return "摘要生成失败"


def summarize_projects(
    projects: List[Dict],
    api_key: str,
    model: str,
    github_token: str,
    max_concurrent: int,
    cache_ttl_hours: int,
    summaries_dir: str,
    readme_excerpt_chars: int,
) -> List[Dict]:
    """
    为每个项目生成中文摘要（有缓存则复用），返回带 'summary' 字段的项目列表。
    """
    client = anthropic.Anthropic(api_key=api_key)
    results = list(projects)  # 浅复制，避免修改原始数据

    # 分离需要生成和已缓存的项目
    to_generate = []
    for i, proj in enumerate(results):
        cached = _load_cached_summary(proj["full_name"], summaries_dir, cache_ttl_hours)
        if cached:
            results[i] = dict(proj, summary=cached)
        else:
            to_generate.append((i, proj))

    if not to_generate:
        return results

    # 并发生成摘要
    def worker(args):
        idx, proj = args
        summary = _generate_summary(proj, client, model, github_token, readme_excerpt_chars)
        _save_cached_summary(proj["full_name"], summary, summaries_dir)
        return idx, summary

    with ThreadPoolExecutor(max_workers=max_concurrent) as executor:
        futures = {executor.submit(worker, item): item for item in to_generate}
        for future in as_completed(futures):
            idx, summary = future.result()
            results[idx] = dict(results[idx], summary=summary)
            time.sleep(0.2)  # 轻微节流

    return results
```

- [ ] **Step 4: 运行确认通过**

```bash
python3 -m pytest tests/test_claude_summarizer.py -v
```

Expected: PASSED (2 tests)

- [ ] **Step 5: Commit**

```bash
git add summarizer/claude_summarizer.py tests/test_claude_summarizer.py
git commit -m "feat: add Claude summarizer with local cache"
```

---

## Task 6: 报告构建模块

**Files:**
- Create: `report/builder.py`
- Test: `tests/test_builder.py`

- [ ] **Step 1: 写失败测试**

新建 `tests/test_builder.py`：

```python
import pytest
import json
from report.builder import build_feishu_messages

TRENDING = [
    {"full_name": "openai/openai-python", "description": "OpenAI SDK",
     "url": "https://github.com/openai/openai-python", "stars_increment": 2100,
     "total_stars": 20000, "language": "Python",
     "summary": "官方 Python SDK，用于集成 OpenAI API，适合快速原型开发。"},
]
INCREMENT = [
    {"full_name": "huggingface/transformers", "description": "Transformers",
     "url": "https://github.com/huggingface/transformers", "stars_increment": 500,
     "total_stars": 120000, "language": "Python",
     "summary": "自然语言处理库，支持多种预训练模型，适合 NLP 任务开发。"},
]
TOTAL = [
    {"full_name": "pytorch/pytorch", "description": "Deep learning framework",
     "url": "https://github.com/pytorch/pytorch", "total_stars": 80000,
     "language": "Python",
     "summary": "深度学习框架，灵活易用，适合研究和生产环境的模型训练。"},
]

def test_build_messages_returns_list():
    messages = build_feishu_messages(
        trending=TRENDING, increment=INCREMENT, total=TOTAL,
        mode="daily", date_str="2026/04/15"
    )
    assert isinstance(messages, list)
    assert len(messages) >= 1

def test_build_messages_valid_json():
    messages = build_feishu_messages(
        trending=TRENDING, increment=INCREMENT, total=TOTAL,
        mode="daily", date_str="2026/04/15"
    )
    for msg in messages:
        # 每条消息应是可序列化的 dict
        json.dumps(msg)

def test_build_messages_contains_project_info():
    messages = build_feishu_messages(
        trending=TRENDING, increment=INCREMENT, total=TOTAL,
        mode="daily", date_str="2026/04/15"
    )
    full_text = json.dumps(messages, ensure_ascii=False)
    assert "openai/openai-python" in full_text
    assert "huggingface/transformers" in full_text
    assert "pytorch/pytorch" in full_text
```

- [ ] **Step 2: 运行确认失败**

```bash
python3 -m pytest tests/test_builder.py -v
```

Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 report/builder.py**

```python
import json
from typing import Dict, List


def _format_stars(n: int) -> str:
    if n >= 1000:
        return f"{n/1000:.1f}k"
    return str(n)


def _build_section_text(title: str, projects: List[Dict], show_increment: bool) -> str:
    lines = [title]
    for i, proj in enumerate(projects, 1):
        stars_str = f"⭐ +{_format_stars(proj.get('stars_increment', 0))}" if show_increment else f"⭐ {_format_stars(proj.get('total_stars', 0))}"
        lang = f"  🐍 {proj['language']}" if proj.get("language") else ""
        lines.append(f"{i}. **{proj['full_name']}**  {stars_str}{lang}")
        lines.append(f"   🔗 {proj['url']}")
        if proj.get("summary"):
            lines.append(f"   📝 {proj['summary']}")
        lines.append("")
    return "\n".join(lines)


def _make_card(header_text: str, body_text: str) -> Dict:
    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": header_text},
                "template": "blue",
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {"tag": "lark_md", "content": body_text},
                }
            ],
        },
    }


def build_feishu_messages(
    trending: List[Dict],
    increment: List[Dict],
    total: List[Dict],
    mode: str,
    date_str: str,
) -> List[Dict]:
    """
    构建飞书卡片消息列表。超过 30KB 时自动拆分为 3 条。
    mode: "daily" | "weekly"
    """
    label = "日报" if mode == "daily" else "周报"
    period = "今日" if mode == "daily" else "本周"

    trending_text = _build_section_text(f"🔥 Trending 榜（{period}）", trending, show_increment=True)
    increment_text = _build_section_text(f"📈 Star 增量榜（近{'24h' if mode == 'daily' else '7d'}）", increment, show_increment=True)
    total_text = _build_section_text("🏆 总 Star 榜", total, show_increment=False)

    header = f"📊 GitHub AI 热榜 · {date_str} {label}"
    combined_body = f"{trending_text}\n\n---\n\n{increment_text}\n\n---\n\n{total_text}"

    combined_card = _make_card(header, combined_body)
    if len(json.dumps(combined_card, ensure_ascii=False).encode("utf-8")) <= 28 * 1024:
        return [combined_card]

    # 超限时拆为 3 条
    return [
        _make_card(f"📊 {date_str} {label} — 🔥 Trending 榜", trending_text),
        _make_card(f"📊 {date_str} {label} — 📈 Star 增量榜", increment_text),
        _make_card(f"📊 {date_str} {label} — 🏆 总 Star 榜", total_text),
    ]
```

- [ ] **Step 4: 运行确认通过**

```bash
python3 -m pytest tests/test_builder.py -v
```

Expected: PASSED (3 tests)

- [ ] **Step 5: Commit**

```bash
git add report/builder.py tests/test_builder.py
git commit -m "feat: add Feishu card report builder"
```

---

## Task 7: 飞书 Webhook 推送模块

**Files:**
- Create: `notifier/feishu_webhook.py`
- Test: `tests/test_feishu_webhook.py`

- [ ] **Step 1: 写失败测试**

新建 `tests/test_feishu_webhook.py`：

```python
import pytest
from unittest.mock import patch, MagicMock
from notifier.feishu_webhook import send_messages

MESSAGES = [
    {"msg_type": "interactive", "card": {"header": {"title": {"content": "Test"}}, "elements": []}}
]

def test_send_messages_success():
    with patch("notifier.feishu_webhook.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"code": 0, "msg": "success"}
        mock_post.return_value = mock_resp
        # 不抛异常即为成功
        send_messages(MESSAGES, webhook_url="https://example.com/hook")

def test_send_messages_retries_on_failure():
    with patch("notifier.feishu_webhook.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.json.return_value = {"code": 9499, "msg": "error"}
        mock_post.return_value = mock_resp
        with patch("notifier.feishu_webhook.time.sleep"):  # 不实际等待
            send_messages(MESSAGES, webhook_url="https://example.com/hook")
        assert mock_post.call_count == 3  # 重试 3 次
```

- [ ] **Step 2: 运行确认失败**

```bash
python3 -m pytest tests/test_feishu_webhook.py -v
```

Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 notifier/feishu_webhook.py**

```python
import logging
import time
from typing import Dict, List

import requests

logger = logging.getLogger(__name__)


def _send_one(message: Dict, webhook_url: str) -> bool:
    """发送单条消息，成功返回 True，失败返回 False。"""
    for attempt in range(3):
        try:
            resp = requests.post(webhook_url, json=message, timeout=10)
            data = resp.json()
            if resp.status_code == 200 and data.get("code") == 0:
                return True
            logger.warning(f"Feishu webhook returned error (attempt {attempt+1}): {data}")
        except requests.RequestException as e:
            logger.warning(f"Feishu webhook request failed (attempt {attempt+1}): {e}")
        if attempt < 2:
            time.sleep(2 ** attempt)  # 指数退避: 1s, 2s
    logger.error("Failed to send Feishu message after 3 attempts")
    return False


def send_messages(messages: List[Dict], webhook_url: str) -> None:
    """依次发送所有消息，失败仅记录日志，不抛异常。"""
    for i, msg in enumerate(messages):
        success = _send_one(msg, webhook_url)
        if success:
            logger.info(f"Message {i+1}/{len(messages)} sent successfully")
        if i < len(messages) - 1:
            time.sleep(0.5)  # 多条消息间轻微延迟
```

- [ ] **Step 4: 运行确认通过**

```bash
python3 -m pytest tests/test_feishu_webhook.py -v
```

Expected: PASSED (2 tests)

- [ ] **Step 5: Commit**

```bash
git add notifier/feishu_webhook.py tests/test_feishu_webhook.py
git commit -m "feat: add Feishu webhook notifier with retry"
```

---

## Task 8: main.py CLI 入口 + 集成串联

**Files:**
- Create: `main.py`

- [ ] **Step 1: 实现 main.py**

```python
#!/usr/bin/env python3
"""
GitHub AI 热榜推送工具
用法：python3 main.py --mode daily|weekly|both
"""
import argparse
import logging
import os
import sys
from datetime import datetime

from config_loader import load_config
from fetchers.trending import fetch_trending
from fetchers.star_total import fetch_star_total
from fetchers.star_increment import fetch_star_increment
from summarizer.claude_summarizer import summarize_projects
from report.builder import build_feishu_messages
from notifier.feishu_webhook import send_messages

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


def run(mode: str, cfg: dict) -> None:
    gh = cfg["github"]
    cl = cfg["claude"]
    fe = cfg["feishu"]
    rp = cfg["report"]

    date_str = datetime.now().strftime("%Y/%m/%d")
    since = "weekly" if mode == "weekly" else "daily"

    logger.info(f"=== 开始抓取 {mode} 数据 ({date_str}) ===")

    # 1. 抓取数据
    logger.info("抓取 Trending 榜...")
    trending = fetch_trending(since=since, github_token=gh["token"], top_n=rp["top_n"])
    logger.info(f"  Trending: {len(trending)} 条")

    logger.info("抓取 Star 增量榜...")
    increment = fetch_star_increment(
        github_token=gh["token"], top_n=rp["top_n"],
        ai_topics=gh["ai_topics"], snapshots_dir="storage/snapshots"
    )
    logger.info(f"  Star 增量: {len(increment)} 条")

    logger.info("抓取 总 Star 榜...")
    total = fetch_star_total(
        github_token=gh["token"], top_n=rp["top_n"], ai_topics=gh["ai_topics"]
    )
    logger.info(f"  总 Star: {len(total)} 条")

    # 2. 合并去重，批量生成摘要
    all_projects = {p["full_name"]: p for p in trending + increment + total}
    logger.info(f"共 {len(all_projects)} 个唯一项目，开始生成摘要...")
    summarized = summarize_projects(
        projects=list(all_projects.values()),
        api_key=cl["api_key"],
        model=cl["model"],
        github_token=gh["token"],
        max_concurrent=cl["max_concurrent"],
        cache_ttl_hours=cl["summary_cache_ttl_hours"],
        summaries_dir="storage/summaries",
        readme_excerpt_chars=rp["readme_excerpt_chars"],
    )
    summary_map = {p["full_name"]: p.get("summary", "") for p in summarized}

    # 将摘要回填
    def enrich(projects):
        return [dict(p, summary=summary_map.get(p["full_name"], "")) for p in projects]

    trending = enrich(trending)
    increment = enrich(increment)
    total = enrich(total)

    # 3. 构建并推送报告
    logger.info("构建飞书消息...")
    messages = build_feishu_messages(trending=trending, increment=increment, total=total,
                                      mode=mode, date_str=date_str)
    logger.info(f"推送 {len(messages)} 条消息到飞书...")
    send_messages(messages, webhook_url=fe["webhook_url"])
    logger.info("=== 完成 ===")


def main():
    parser = argparse.ArgumentParser(description="GitHub AI 热榜推送工具")
    parser.add_argument("--mode", choices=["daily", "weekly", "both"], default="both",
                        help="推送模式：daily / weekly / both")
    parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    args = parser.parse_args()

    cfg = load_config(args.config)

    if args.mode == "both":
        run("daily", cfg)
        run("weekly", cfg)
    else:
        run(args.mode, cfg)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: 手动测试（需要真实 Token）**

```bash
cd /home/dulian/disk/tools/github-ai-trending
# 确保 config.yaml 已填写真实 Token
python3 main.py --mode daily
```

Expected: 控制台输出抓取和推送日志，飞书机器人收到卡片消息。

- [ ] **Step 3: Commit**

```bash
git add main.py
git commit -m "feat: add main CLI entry point"
```

---

## Task 9: cron 定时任务配置

**Files:**
- Create: `scheduler/cron_setup.sh`

- [ ] **Step 1: 实现 cron_setup.sh**

```bash
#!/bin/bash
# 自动将 GitHub AI 热榜推送任务写入 crontab
# 用法: bash scheduler/cron_setup.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$(which python3)"
LOG_DIR="$SCRIPT_DIR/logs"
mkdir -p "$LOG_DIR"

DAILY_JOB="0 9 * * * cd $SCRIPT_DIR && $PYTHON main.py --mode daily >> $LOG_DIR/daily.log 2>&1"
WEEKLY_JOB="0 9 * * 1 cd $SCRIPT_DIR && $PYTHON main.py --mode weekly >> $LOG_DIR/weekly.log 2>&1"

# 读取现有 crontab，过滤掉旧的同名任务，追加新任务
(crontab -l 2>/dev/null | grep -v "github-ai-trending\|main.py --mode"; \
 echo "# github-ai-trending daily"; echo "$DAILY_JOB"; \
 echo "# github-ai-trending weekly"; echo "$WEEKLY_JOB") | crontab -

echo "✅ Crontab 已更新："
echo "  每天 09:00  → python3 main.py --mode daily"
echo "  每周一 09:00 → python3 main.py --mode weekly"
echo ""
echo "当前 crontab："
crontab -l | grep -A1 "github-ai-trending"
```

- [ ] **Step 2: 赋予执行权限**

```bash
chmod +x /home/dulian/disk/tools/github-ai-trending/scheduler/cron_setup.sh
```

- [ ] **Step 3: 运行安装 cron**

```bash
bash /home/dulian/disk/tools/github-ai-trending/scheduler/cron_setup.sh
```

Expected: 输出 "✅ Crontab 已更新" 并显示两条 cron 规则。

- [ ] **Step 4: Commit**

```bash
git add scheduler/cron_setup.sh
git commit -m "feat: add cron setup script"
```

---

## Task 10: 全量测试 + 最终整理

- [ ] **Step 1: 运行全部测试**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python3 -m pytest tests/ -v
```

Expected: 全部 PASSED，无 FAILED。

- [ ] **Step 2: 检查 .gitignore 确保 config.yaml 未被追踪**

```bash
git status
```

Expected: `config.yaml` 不出现在 `git status` 输出中。

- [ ] **Step 3: 最终 commit**

```bash
git add .
git commit -m "chore: final cleanup and test verification"
```

- [ ] **Step 4: 验证手动运行**

```bash
python3 main.py --mode daily --config config.yaml
```

Expected: 飞书机器人收到包含三榜数据和 AI 摘要的卡片消息。
