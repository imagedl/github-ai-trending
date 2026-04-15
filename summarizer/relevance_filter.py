import hashlib
import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)
_LLM_MODEL = "claude-haiku-4-5-20251001"

RELEVANCE_DIR = "storage/relevance"
RELEVANCE_TTL_HOURS = 7 * 24  # 7 天

# 命中任一关键词则直接排除（黑名单）
_EXCLUDE_KEYWORDS = [
    "tensorflow", "pytorch", "torch", "transformers", "huggingface",
    "llama-factory", "llamafactory", "unsloth", "fine-tun", "finetun",
    # 图像/视频生成
    "stable-diffusion", "stablediffusion", "comfyui", "comfy-ui",
    "text-to-image", "image generation", "video generation", "moneyprinter",
    # 量化/金融
    "trading", "stock", "quantitative", "quant", "qlib",
    # 纯教程/课程
    "课程", "教程", "tutorial", "course", "beginner", "learn-", "from-scratch",
    "cs-video", "d2l",
    # 聊天/角色扮演
    "sillytavern", "silly-tavern", "roleplay",
]

# 命中任一关键词则直接通过（白名单）
_INCLUDE_KEYWORDS = [
    # AI 编程工具
    "claude", "copilot", "codex", "cursor", "codebase", "code intel",
    "code graph", "code search", "code review", "code analys",
    # Agent / 自动化
    "agent", "workflow", "automat", "orchestrat",
    # 开发效率工具
    "cli", "terminal", "devtool", "dev tool", "ide", "plugin", "extension",
    "linter", "formatter", "debugger", "profiler",
    # 本地 AI / LLM 服务
    "ollama", "local llm", "local model", "self-host", "self host", "open-webui",
    "litellm", "openai-compatible",
    # 知识库 / RAG / 文档
    "rag", "knowledge base", "knowledge graph", "document", "docling",
    "retrieval", "embedding",
    # 数据抓取 / API
    "scraping", "scraper", "crawl", "crawler", "firecrawl", "api",
    # 通用实用工具
    "n8n", "supabase", "context7", "mem", "memory",
    # AI 助手 / 对话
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
            model=_LLM_MODEL,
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
