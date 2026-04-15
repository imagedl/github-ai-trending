import base64
import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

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

请直接输出摘要内容，不要加任何前缀或标号。"""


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


def _load_cached_summary(full_name: str, summaries_dir: str, ttl_hours: int) -> Optional[str]:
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
        json.dump(
            {"full_name": full_name, "summary": summary, "cached_at": datetime.now().isoformat()},
            f, ensure_ascii=False,
        )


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
    """为每个项目生成中文摘要（有缓存则复用），返回带 'summary' 字段的项目列表。"""
    client = anthropic.Anthropic(api_key=api_key)
    results = [dict(p) for p in projects]  # 深复制，避免修改原始数据

    to_generate = []
    for i, proj in enumerate(results):
        cached = _load_cached_summary(proj["full_name"], summaries_dir, cache_ttl_hours)
        if cached is not None:
            results[i]["summary"] = cached
        else:
            to_generate.append((i, proj))

    if not to_generate:
        return results

    def worker(args):
        idx, proj = args
        summary = _generate_summary(proj, client, model, github_token, readme_excerpt_chars)
        _save_cached_summary(proj["full_name"], summary, summaries_dir)
        return idx, summary

    with ThreadPoolExecutor(max_workers=max_concurrent) as executor:
        futures = {executor.submit(worker, item): item for item in to_generate}
        for future in as_completed(futures):
            idx, summary = future.result()
            results[idx]["summary"] = summary

    return results
