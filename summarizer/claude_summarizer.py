import base64
import hashlib
import json
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

FAILED_SUMMARY = "摘要生成失败"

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

要求：
- 直接输出摘要内容，不要加任何前缀或标号
- 用 **粗体** 标注最关键的功能词或优势词（每段最多 1-2 处），如 **节省 75% token**、**本地部署**、**代码知识图谱**"""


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
    # 旧的失败缓存：删除并返回 None，强制重新生成
    if data.get("summary") == FAILED_SUMMARY:
        path.unlink(missing_ok=True)
        return None
    cached_at = datetime.fromisoformat(data["cached_at"])
    if datetime.now() - cached_at > timedelta(hours=ttl_hours):
        return None
    return data["summary"]


def _save_cached_summary(full_name: str, summary: str, summaries_dir: str) -> None:
    # 不缓存失败结果，保留下次重试机会
    if summary == FAILED_SUMMARY:
        return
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
    max_retries: int = 3,
) -> str:
    readme = _get_readme(project["full_name"], github_token, readme_excerpt_chars)
    prompt = SUMMARY_PROMPT.format(
        name=project["full_name"],
        description=project.get("description", ""),
        readme_excerpt=readme or "（无 README）",
    )
    for attempt in range(max_retries):
        try:
            message = client.messages.create(
                model=model,
                max_tokens=600,
                messages=[{"role": "user", "content": prompt}],
            )
            # 优先取 TextBlock；若只有 ThinkingBlock，取其 thinking 字段的首句
            text_result = None
            thinking_result = None
            for block in message.content:
                if hasattr(block, "text") and block.text.strip():
                    text_result = block.text.strip()
                    break
                if hasattr(block, "thinking") and block.thinking.strip() and not thinking_result:
                    thinking_result = block.thinking.strip()
            if text_result:
                return text_result
            # ThinkingBlock-only：用极简 prompt 重试一次
            logger.warning(f"ThinkingBlock-only for {project['full_name']}, retrying with simple prompt")
            try:
                desc = project.get("description", "")
                simple_prompt = f"用中文一句话介绍这个GitHub项目（不超过80字）：{project['full_name']}，描述：{desc}"
                msg2 = client.messages.create(
                    model=model, max_tokens=200,
                    messages=[{"role": "user", "content": simple_prompt}],
                )
                for b in msg2.content:
                    if hasattr(b, "text") and b.text.strip():
                        return b.text.strip()
            except Exception as e2:
                logger.warning(f"Simple prompt retry also failed for {project['full_name']}: {e2}")
            # 最终兜底：用 description
            desc = project.get("description", "").strip()
            return desc if desc else FAILED_SUMMARY
        except Exception as e:
            wait = 10 * (2 ** attempt)  # 10s, 20s, 40s
            logger.warning(
                f"Claude API error for {project['full_name']} "
                f"(attempt {attempt+1}/{max_retries}): {e}. "
                f"Retrying in {wait}s..."
            )
            if attempt < max_retries - 1:
                time.sleep(wait)
    logger.error(f"All {max_retries} attempts failed for {project['full_name']}")
    return FAILED_SUMMARY


def summarize_projects(
    projects: List[Dict],
    api_key: str,
    model: str,
    github_token: str,
    max_concurrent: int,
    cache_ttl_hours: int,
    summaries_dir: str,
    readme_excerpt_chars: int,
    base_url: Optional[str] = None,
) -> List[Dict]:
    """为每个项目生成中文摘要（有缓存则复用），返回带 'summary' 字段的项目列表。"""
    client_kwargs = {"api_key": api_key}
    if base_url:
        client_kwargs["base_url"] = base_url
    client = anthropic.Anthropic(**client_kwargs)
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

    for i, (idx, proj) in enumerate(to_generate):
        logger.info(f"生成摘要 [{i+1}/{len(to_generate)}]: {proj['full_name']}")
        summary = _generate_summary(proj, client, model, github_token, readme_excerpt_chars)
        _save_cached_summary(proj["full_name"], summary, summaries_dir)
        results[idx]["summary"] = summary
        if i < len(to_generate) - 1:
            time.sleep(2)  # 每次请求后等待，避免 429

    return results
