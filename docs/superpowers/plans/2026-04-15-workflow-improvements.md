# Workflow Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 github-ai-trending 项目添加三项工作流优化：①项目去重+趋势追踪（seen_projects）；②LLM 二次相关性判断替换静态关键词过滤；③dry-run 模式 + `--dry-run` 标志。

**Architecture:**
- `storage/seen_projects.json` 跟踪每个项目的上榜历史，在 `fetch_and_summarize()` 后写入，在 `build_feishu_cards()` 前读取并注入元数据。
- `summarizer/relevance_filter.py` 新增 LLM 二次判断路径，复用 `storage/relevance/` 缓存目录（已存在），TTL=7天；静态关键词作为快速预筛选，只有"边界项目"才调用 Claude。
- `main.py` 新增 `--dry-run` 参数，跳过 `_send_cards()` 改为打印卡片 JSON。

**Tech Stack:** Python 3.10+, anthropic SDK（已有）, pytest（已有）

---

## 文件变更清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `storage/tracker.py` | 新建 | seen_projects 读写逻辑 |
| `summarizer/relevance_filter.py` | 修改 | 新增 LLM 二次判断 + 缓存读写 |
| `report/builder.py` | 修改 | 项目渲染时注入上榜次数/趋势标签 |
| `main.py` | 修改 | 集成 tracker、传入 client 给 filter、新增 --dry-run |
| `tests/test_tracker.py` | 新建 | tracker 单元测试 |
| `tests/test_relevance_filter.py` | 新建/修改 | LLM 路径测试（mock Claude） |
| `tests/test_builder.py` | 修改 | 验证趋势标签渲染 |

---

## Task 1: seen_projects 追踪器（storage/tracker.py）

**Files:**
- Create: `storage/tracker.py`
- Create: `tests/test_tracker.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_tracker.py
import json
import pytest
from pathlib import Path
from storage.tracker import load_seen, save_seen, enrich_with_seen

def test_load_seen_returns_empty_when_file_missing(tmp_path):
    result = load_seen(tmp_path / "seen.json")
    assert result == {}

def test_save_and_reload(tmp_path):
    path = tmp_path / "seen.json"
    data = {"owner/repo": {"count": 2, "first_seen": "2026-01-01", "last_seen": "2026-04-15"}}
    save_seen(data, path)
    assert load_seen(path) == data

def test_enrich_new_project(tmp_path):
    seen = {}
    projects = [{"full_name": "owner/repo", "description": "test"}]
    enriched = enrich_with_seen(projects, seen, date_str="2026/04/15")
    assert enriched[0]["seen_count"] == 1
    assert seen["owner/repo"]["count"] == 1
    assert seen["owner/repo"]["first_seen"] == "2026/04/15"

def test_enrich_existing_project(tmp_path):
    seen = {"owner/repo": {"count": 2, "first_seen": "2026/04/01", "last_seen": "2026/04/14"}}
    projects = [{"full_name": "owner/repo", "description": "test"}]
    enriched = enrich_with_seen(projects, seen, date_str="2026/04/15")
    assert enriched[0]["seen_count"] == 3
    assert seen["owner/repo"]["count"] == 3

def test_enrich_trending_label(tmp_path):
    seen = {"owner/repo": {"count": 2, "first_seen": "2026/04/13", "last_seen": "2026/04/14",
                           "consecutive_days": 2}}
    projects = [{"full_name": "owner/repo", "description": "test"}]
    enriched = enrich_with_seen(projects, seen, date_str="2026/04/15")
    assert enriched[0]["trending_label"] == "🚀 持续上升"
```

- [ ] **Step 2: 运行测试，确认失败**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -m pytest tests/test_tracker.py -v 2>&1 | head -30
```

期望：`ModuleNotFoundError: No module named 'storage.tracker'`

- [ ] **Step 3: 实现 storage/tracker.py**

```python
# storage/tracker.py
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List


SEEN_PATH = Path("storage/seen_projects.json")
TRENDING_THRESHOLD = 3  # 连续 N 天上榜触发"持续上升"标签


def load_seen(path: Path = SEEN_PATH) -> Dict:
    """加载 seen_projects.json，文件不存在则返回空字典。"""
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_seen(data: Dict, path: Path = SEEN_PATH) -> None:
    """保存 seen_projects.json。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def enrich_with_seen(projects: List[Dict], seen: Dict, date_str: str) -> List[Dict]:
    """
    为每个项目注入 seen_count、trending_label 字段，并更新 seen 字典（原地修改）。
    date_str: "2026/04/15" 格式
    """
    result = []
    for proj in projects:
        name = proj["full_name"]
        entry = seen.get(name)

        if entry is None:
            # 首次出现
            seen[name] = {
                "count": 1,
                "first_seen": date_str,
                "last_seen": date_str,
                "consecutive_days": 1,
            }
            proj = dict(proj, seen_count=1, trending_label="")
        else:
            new_count = entry["count"] + 1
            # 连续天数：若 last_seen 是昨天，则 consecutive+1，否则重置为 1
            consecutive = entry.get("consecutive_days", 1)
            if entry["last_seen"] != date_str:
                consecutive = consecutive + 1 if _is_yesterday(entry["last_seen"], date_str) else 1

            seen[name] = {
                "count": new_count,
                "first_seen": entry["first_seen"],
                "last_seen": date_str,
                "consecutive_days": consecutive,
            }
            label = "🚀 持续上升" if consecutive >= TRENDING_THRESHOLD else ""
            proj = dict(proj, seen_count=new_count, trending_label=label)

        result.append(proj)
    return result


def _is_yesterday(last_seen: str, today: str) -> bool:
    """判断 last_seen 是否是 today 的前一天（支持 YYYY/MM/DD 格式）。"""
    try:
        fmt = "%Y/%m/%d"
        last = datetime.strptime(last_seen, fmt)
        now = datetime.strptime(today, fmt)
        return (now - last).days == 1
    except ValueError:
        return False
```

- [ ] **Step 4: 在 storage/ 目录添加 `__init__.py`**

```bash
touch /home/dulian/disk/tools/github-ai-trending/storage/__init__.py
```

- [ ] **Step 5: 运行测试，确认通过**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -m pytest tests/test_tracker.py -v
```

期望：5 个测试全部 PASS

- [ ] **Step 6: Commit**

```bash
cd /home/dulian/disk/tools/github-ai-trending
git add storage/__init__.py storage/tracker.py tests/test_tracker.py
git commit -m "feat: add seen_projects tracker for dedup and trending labels"
```

---

## Task 2: report/builder.py 渲染上榜次数和趋势标签

**Files:**
- Modify: `report/builder.py:11-24`
- Modify: `tests/test_builder.py`

- [ ] **Step 1: 写失败测试**

打开 `tests/test_builder.py`，在文件末尾追加：

```python
def test_render_project_with_seen_count():
    from report.builder import _render_project_list
    projects = [{
        "full_name": "owner/repo",
        "description": "desc",
        "url": "https://github.com/owner/repo",
        "stars_increment": 100,
        "total_stars": 1000,
        "language": "Python",
        "summary": "测试摘要",
        "seen_count": 3,
        "trending_label": "🚀 持续上升",
    }]
    output = _render_project_list(projects, show_increment=True)
    assert "上榜 3 次" in output
    assert "🚀 持续上升" in output

def test_render_project_no_seen_count():
    from report.builder import _render_project_list
    projects = [{
        "full_name": "owner/repo",
        "url": "https://github.com/owner/repo",
        "stars_increment": 50,
        "total_stars": 500,
    }]
    # 无 seen_count 字段时不应报错，且不含上榜信息
    output = _render_project_list(projects, show_increment=True)
    assert "上榜" not in output
```

- [ ] **Step 2: 运行测试，确认失败**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -m pytest tests/test_builder.py::test_render_project_with_seen_count -v
```

期望：FAIL，`AssertionError: assert "上榜 3 次" in output`

- [ ] **Step 3: 修改 report/builder.py 的 `_render_project_list`**

将 `_render_project_list` 函数替换为：

```python
def _render_project_list(projects: List[Dict], show_increment: bool) -> str:
    lines = []
    for i, proj in enumerate(projects, 1):
        if show_increment:
            stars_str = f"⭐ +{_format_stars(proj.get('stars_increment', 0))}"
        else:
            stars_str = f"⭐ {_format_stars(proj.get('total_stars', 0))}"
        lang = f"  🐍 {proj['language']}" if proj.get("language") else ""

        # 上榜次数和趋势标签
        seen_count = proj.get("seen_count")
        trending_label = proj.get("trending_label", "")
        meta_parts = []
        if seen_count and seen_count > 1:
            meta_parts.append(f"上榜 {seen_count} 次")
        if trending_label:
            meta_parts.append(trending_label)
        meta_str = f"  {'  '.join(meta_parts)}" if meta_parts else ""

        lines.append(f"**{i}. {proj['full_name']}**  {stars_str}{lang}{meta_str}")
        lines.append(f"🔗 {proj['url']}")
        if proj.get("summary"):
            lines.append(f"📝 {proj['summary']}")
        lines.append("")
    return "\n".join(lines)
```

- [ ] **Step 4: 运行全部 builder 测试**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -m pytest tests/test_builder.py -v
```

期望：全部 PASS

- [ ] **Step 5: Commit**

```bash
cd /home/dulian/disk/tools/github-ai-trending
git add report/builder.py tests/test_builder.py
git commit -m "feat: show seen_count and trending_label in feishu cards"
```

---

## Task 3: main.py 集成 seen_projects tracker

**Files:**
- Modify: `main.py`

- [ ] **Step 1: 在 `fetch_and_summarize()` 末尾（`repair_failed_summaries` 调用之前）集成 tracker**

在 `main.py` 顶部 import 块中追加：

```python
from storage.tracker import load_seen, save_seen, enrich_with_seen
```

在 `fetch_and_summarize()` 函数中，找到以下代码段：

```python
    # 存储中间结果
    out = _report_path(mode)
```

在它**之前**插入：

```python
    # 加载 seen_projects，注入上榜次数/趋势标签，更新记录
    seen = load_seen()
    trending = enrich_with_seen(trending, seen, date_str)
    increment = enrich_with_seen(increment, seen, date_str)
    total = enrich_with_seen(total, seen, date_str)
    save_seen(seen)
    logger.info(f"seen_projects 已更新，共追踪 {len(seen)} 个项目")
```

- [ ] **Step 2: 手动验证 import 无报错**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -c "from main import fetch_and_summarize; print('OK')"
```

期望：`OK`

- [ ] **Step 3: Commit**

```bash
cd /home/dulian/disk/tools/github-ai-trending
git add main.py
git commit -m "feat: integrate seen_projects tracker into fetch pipeline"
```

---

## Task 4: LLM 二次相关性判断（relevance_filter.py）

**Files:**
- Modify: `summarizer/relevance_filter.py`
- Create: `tests/test_relevance_filter.py`

**设计说明：** 静态黑白名单作为"快速通道"——黑名单命中直接拒绝，白名单命中直接通过；只有两者都未命中的"灰色项目"才调用 Claude 做二次判断。`storage/relevance/` 目录中已有缓存文件（格式：`{"full_name": "...", "score": 0|1, "cached_at": "..."}`），TTL=7天，score=1 表示相关。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_relevance_filter.py
import json
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
from summarizer.relevance_filter import (
    filter_relevant,
    _is_relevant,
    _llm_judge_relevance,
    RELEVANCE_TTL_HOURS,
)


def _make_proj(full_name, description="", summary=""):
    return {"full_name": full_name, "description": description, "summary": summary}


def test_blacklist_excludes():
    proj = _make_proj("user/pytorch-trainer", description="pytorch training framework")
    assert _is_relevant(proj) is False


def test_whitelist_includes():
    proj = _make_proj("user/cool-agent", description="an AI agent workflow tool")
    assert _is_relevant(proj) is True


def test_llm_judge_uses_cache(tmp_path):
    """命中缓存时不调用 Claude。"""
    import hashlib
    full_name = "user/borderline-repo"
    key = hashlib.md5(full_name.encode()).hexdigest()
    cache_file = tmp_path / f"{key}.json"
    cache_file.write_text(json.dumps({
        "full_name": full_name,
        "score": 1,
        "cached_at": "2099-01-01T00:00:00"  # 远未过期
    }))

    mock_client = MagicMock()
    result = _llm_judge_relevance(
        _make_proj(full_name), mock_client, relevance_dir=str(tmp_path)
    )
    assert result is True
    mock_client.messages.create.assert_not_called()


def test_llm_judge_calls_claude_on_cache_miss(tmp_path):
    """缓存未命中时调用 Claude，并写入缓存。"""
    import hashlib
    full_name = "user/borderline-repo"

    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="是", spec=["text"])]
    mock_client.messages.create.return_value = mock_response

    result = _llm_judge_relevance(
        _make_proj(full_name), mock_client, relevance_dir=str(tmp_path)
    )
    assert result is True
    mock_client.messages.create.assert_called_once()

    # 验证缓存写入
    key = hashlib.md5(full_name.encode()).hexdigest()
    cache_file = tmp_path / f"{key}.json"
    assert cache_file.exists()
    data = json.loads(cache_file.read_text())
    assert data["score"] == 1


def test_filter_relevant_without_client_falls_back_to_keyword():
    """不传 client 时，灰色项目直接排除（等同旧行为）。"""
    proj = _make_proj("user/grey-area", description="some new tech tool")
    result = filter_relevant([proj], top_n=10, client=None)
    assert result == []


def test_filter_relevant_with_client_llm_judges_grey(tmp_path):
    """传入 client 时，灰色项目由 LLM 判断。"""
    proj = _make_proj("user/grey-area", description="some new tech tool")

    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="是", spec=["text"])]
    mock_client.messages.create.return_value = mock_response

    with patch("summarizer.relevance_filter.RELEVANCE_DIR", str(tmp_path)):
        result = filter_relevant([proj], top_n=10, client=mock_client)
    assert len(result) == 1
```

- [ ] **Step 2: 运行测试，确认失败**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -m pytest tests/test_relevance_filter.py -v 2>&1 | head -40
```

期望：`ImportError` 或 `AssertionError`（`_llm_judge_relevance` 不存在）

- [ ] **Step 3: 修改 summarizer/relevance_filter.py**

用以下完整内容替换 `summarizer/relevance_filter.py`：

```python
import hashlib
import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

RELEVANCE_DIR = "storage/relevance"
RELEVANCE_TTL_HOURS = 7 * 24  # 7 天

# 命中任一关键词则直接排除（黑名单）
_EXCLUDE_KEYWORDS = [
    "tensorflow", "pytorch", "torch", "transformers", "huggingface",
    "llama-factory", "llamafactory", "unsloth", "fine-tun", "finetun",
    "stable-diffusion", "stablediffusion", "comfyui", "comfy-ui",
    "text-to-image", "image generation", "video generation", "moneyprinter",
    "trading", "stock", "quantitative", "quant", "qlib",
    "课程", "教程", "tutorial", "course", "beginner", "learn-", "from-scratch",
    "cs-video", "d2l",
    "sillytavern", "silly-tavern", "roleplay",
]

# 命中任一关键词则直接通过（白名单）
_INCLUDE_KEYWORDS = [
    "claude", "copilot", "codex", "cursor", "codebase", "code intel",
    "code graph", "code search", "code review", "code analys",
    "agent", "workflow", "automat", "orchestrat",
    "cli", "terminal", "devtool", "dev tool", "ide", "plugin", "extension",
    "linter", "formatter", "debugger", "profiler",
    "ollama", "local llm", "local model", "self-host", "self host", "open-webui",
    "litellm", "openai-compatible",
    "rag", "knowledge base", "knowledge graph", "document", "docling",
    "retrieval", "embedding",
    "scraping", "scraper", "crawl", "crawler", "firecrawl", "api",
    "n8n", "supabase", "context7", "mem", "memory",
    "assistant", "chat", "open-webui",
]

_LLM_JUDGE_PROMPT = """你是一个技术筛选助手，帮助软件工程师判断 GitHub 项目是否值得关注。

判断标准：
- **值得关注**：与 AI 工具开发、Agent、RAG、开发效率工具、本地大模型部署、代码分析/生成工具等直接相关
- **不值得关注**：纯教程/课程、金融量化、图像/视频生成艺术工具、聊天角色扮演等与软件工程日常工作无关的项目

项目名称：{full_name}
描述：{description}
摘要：{summary}

请只回答"是"（值得关注）或"否"（不值得关注），不要解释。"""


def _cache_path(full_name: str, relevance_dir: str) -> Path:
    key = hashlib.md5(full_name.encode()).hexdigest()
    return Path(relevance_dir) / f"{key}.json"


def _load_relevance_cache(full_name: str, relevance_dir: str) -> Optional[bool]:
    """返回缓存的判断结果（True/False），缓存不存在或过期返回 None。"""
    path = _cache_path(full_name, relevance_dir)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        cached_at = datetime.fromisoformat(data["cached_at"])
        if datetime.now() - cached_at > timedelta(hours=RELEVANCE_TTL_HOURS):
            return None
        return bool(data.get("score", 0))
    except Exception:
        return None


def _save_relevance_cache(full_name: str, is_relevant: bool, relevance_dir: str) -> None:
    Path(relevance_dir).mkdir(parents=True, exist_ok=True)
    path = _cache_path(full_name, relevance_dir)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(
            {"full_name": full_name, "score": int(is_relevant),
             "cached_at": datetime.now().isoformat()},
            f, ensure_ascii=False,
        )


def _llm_judge_relevance(
    project: Dict,
    client,
    relevance_dir: str = RELEVANCE_DIR,
) -> bool:
    """调用 Claude 判断灰色项目的相关性，结果缓存到 relevance_dir。"""
    full_name = project["full_name"]

    cached = _load_relevance_cache(full_name, relevance_dir)
    if cached is not None:
        logger.debug(f"[relevance cache] {full_name} -> {cached}")
        return cached

    prompt = _LLM_JUDGE_PROMPT.format(
        full_name=full_name,
        description=project.get("description", ""),
        summary=project.get("summary", ""),
    )
    try:
        resp = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=10,
            messages=[{"role": "user", "content": prompt}],
        )
        answer = ""
        for block in resp.content:
            if hasattr(block, "text"):
                answer = block.text.strip()
                break
        is_relevant = answer.startswith("是")
        logger.info(f"[relevance LLM] {full_name} -> {'是' if is_relevant else '否'}")
    except Exception as e:
        logger.warning(f"[relevance LLM] {full_name} 调用失败: {e}，默认排除")
        is_relevant = False

    _save_relevance_cache(full_name, is_relevant, relevance_dir)
    return is_relevant


def _classify(project: Dict) -> str:
    """返回 'exclude'（黑名单）/ 'include'（白名单）/ 'grey'（需 LLM 判断）"""
    text = (
        project.get("full_name", "") + " " +
        project.get("description", "") + " " +
        project.get("summary", "")
    ).lower()

    for kw in _EXCLUDE_KEYWORDS:
        if kw in text:
            logger.debug(f"黑名单排除 [{kw}]: {project['full_name']}")
            return "exclude"

    for kw in _INCLUDE_KEYWORDS:
        if kw in text:
            return "include"

    return "grey"


def _is_relevant(project: Dict) -> bool:
    """纯关键词判断（不调用 LLM），供向后兼容和测试使用。"""
    return _classify(project) == "include"


def filter_relevant(
    projects: List[Dict],
    top_n: int,
    client=None,
    relevance_dir: str = RELEVANCE_DIR,
    **kwargs,
) -> List[Dict]:
    """
    过滤相关项目：
    - 黑名单命中 → 直接排除
    - 白名单命中 → 直接保留
    - 灰色项目 → 若传入 client 则用 LLM 判断，否则排除
    返回前 top_n 个（保持原顺序）。
    """
    filtered = []
    grey_count = 0
    for p in projects:
        classification = _classify(p)
        if classification == "exclude":
            continue
        elif classification == "include":
            filtered.append(p)
        else:
            grey_count += 1
            if client is not None:
                if _llm_judge_relevance(p, client, relevance_dir):
                    filtered.append(p)
            # client=None 时灰色项目默认排除

    logger.info(
        f"相关性过滤: {len(projects)} -> {len(filtered)} 个项目"
        f"（灰色项目 {grey_count} 个{'由LLM判断' if client else '已排除'}），取前 {top_n}"
    )
    return filtered[:top_n]
```

- [ ] **Step 4: 运行测试**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -m pytest tests/test_relevance_filter.py -v
```

期望：全部 PASS

- [ ] **Step 5: Commit**

```bash
cd /home/dulian/disk/tools/github-ai-trending
git add summarizer/relevance_filter.py tests/test_relevance_filter.py
git commit -m "feat: add LLM-based relevance judging for grey-zone projects"
```

---

## Task 5: main.py 传入 client 给 filter_relevant

**Files:**
- Modify: `main.py`

当前 `main.py` 调用 `filter_relevant(increment, top_n=top_n)` 没有传 `client`，需要传入 Claude client 以启用 LLM 判断。

- [ ] **Step 1: 修改 `fetch_and_summarize()` 中的 filter_relevant 调用**

在 `main.py` 中找到：

```python
    rf = rp.get("relevance_filter", {})
    if rf.get("enabled", True):
        top_n = rf.get("top_n", 10)
        logger.info("对增量榜进行相关性过滤...")
        increment = filter_relevant(increment, top_n=top_n)
        logger.info("对总 Star 榜进行相关性过滤...")
        total = filter_relevant(total, top_n=top_n)
```

替换为：

```python
    rf = rp.get("relevance_filter", {})
    if rf.get("enabled", True):
        top_n = rf.get("top_n", 10)
        # 构建 Claude client 用于 LLM 二次相关性判断
        client_kwargs = {"api_key": cl["api_key"]}
        if cl.get("base_url"):
            client_kwargs["base_url"] = cl["base_url"]
        import anthropic as _anthropic
        relevance_client = _anthropic.Anthropic(**client_kwargs)
        logger.info("对增量榜进行相关性过滤（LLM二次判断已启用）...")
        increment = filter_relevant(increment, top_n=top_n, client=relevance_client)
        logger.info("对总 Star 榜进行相关性过滤（LLM二次判断已启用）...")
        total = filter_relevant(total, top_n=top_n, client=relevance_client)
```

- [ ] **Step 2: 验证 import 无报错**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -c "from main import fetch_and_summarize; print('OK')"
```

期望：`OK`

- [ ] **Step 3: Commit**

```bash
cd /home/dulian/disk/tools/github-ai-trending
git add main.py
git commit -m "feat: pass Claude client to filter_relevant for LLM grey-zone judging"
```

---

## Task 6: --dry-run 模式

**Files:**
- Modify: `main.py`

- [ ] **Step 1: 在 `main()` 的 argparse 中新增 `--dry-run` 参数**

找到：

```python
    parser.add_argument(
        "--stage", choices=["fetch", "push", "all"], default="all",
        help="fetch=只抓取存储, push=只推送, all=一步完成(默认)"
    )
```

在它后面追加：

```python
    parser.add_argument(
        "--dry-run", action="store_true", default=False,
        help="dry-run 模式：只打印卡片 JSON，不实际推送飞书"
    )
```

- [ ] **Step 2: 修改 `push_report()` 函数，支持 dry_run 参数**

找到：

```python
def push_report(mode: str, cfg: dict) -> None:
    """阶段二：读取本地结果并推送飞书。早上 9:30 运行。"""
```

替换整个函数为：

```python
def push_report(mode: str, cfg: dict, dry_run: bool = False) -> None:
    """阶段二：读取本地结果并推送飞书。早上 9:30 运行。"""
    out = _report_path(mode)
    if not out.exists():
        logger.error(f"找不到报告文件 {out}，请先运行 fetch 阶段")
        return

    with open(out, "r", encoding="utf-8") as f:
        data = json.load(f)

    logger.info(f"=== [push] 推送 {mode} 报告（数据时间: {data['fetched_at']}）===")
    cards = build_feishu_cards(
        trending=data["trending"], increment=data["increment"],
        total=data["total"], mode=data["mode"], date_str=data["date_str"],
    )

    if dry_run:
        logger.info(f"[dry-run] 共 {len(cards)} 张卡片，不实际发送：")
        for i, card in enumerate(cards, 1):
            print(f"\n--- Card {i} ---")
            print(json.dumps(card, ensure_ascii=False, indent=2))
        logger.info("=== [push] dry-run 完成 ===")
        return

    logger.info(f"发送 {len(cards)} 张卡片...")
    _send_cards(cards, cfg)
    logger.info("=== [push] 完成 ===")
```

- [ ] **Step 3: 在 `run()` 和 `main()` 中传递 dry_run**

找到：

```python
def run(mode: str, cfg: dict) -> None:
    """兼容旧用法：抓取+推送一步完成。"""
    fetch_and_summarize(mode, cfg)
    push_report(mode, cfg)
```

替换为：

```python
def run(mode: str, cfg: dict, dry_run: bool = False) -> None:
    """兼容旧用法：抓取+推送一步完成。"""
    fetch_and_summarize(mode, cfg)
    push_report(mode, cfg, dry_run=dry_run)
```

找到 `main()` 内的：

```python
    for m in modes:
        if args.stage == "fetch":
            fetch_and_summarize(m, cfg)
        elif args.stage == "push":
            push_report(m, cfg)
        else:
            run(m, cfg)
```

替换为：

```python
    dry_run = args.dry_run
    for m in modes:
        if args.stage == "fetch":
            fetch_and_summarize(m, cfg)
        elif args.stage == "push":
            push_report(m, cfg, dry_run=dry_run)
        else:
            run(m, cfg, dry_run=dry_run)
```

- [ ] **Step 4: 验证 `--help` 输出包含 dry-run**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python main.py --help | grep dry-run
```

期望：`--dry-run  dry-run 模式：只打印卡片 JSON，不实际推送飞书`

- [ ] **Step 5: Commit**

```bash
cd /home/dulian/disk/tools/github-ai-trending
git add main.py
git commit -m "feat: add --dry-run flag to print cards without sending to feishu"
```

---

## Task 7: 运行完整测试套件验证

- [ ] **Step 1: 运行全部测试**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -m pytest tests/ -v
```

期望：全部测试 PASS，无 ERROR

- [ ] **Step 2: 检查 storage/__init__.py 是否影响其他模块**

```bash
cd /home/dulian/disk/tools/github-ai-trending
python -c "
from storage.tracker import load_seen, save_seen, enrich_with_seen
from summarizer.relevance_filter import filter_relevant, _llm_judge_relevance
from report.builder import build_feishu_cards
from main import fetch_and_summarize, push_report
print('All imports OK')
"
```

期望：`All imports OK`

- [ ] **Step 3: 最终 commit（如有遗漏文件）**

```bash
cd /home/dulian/disk/tools/github-ai-trending
git status
# 如有未提交文件，按需 git add + commit
```
