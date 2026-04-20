"""
AI 知识抓取器 — 从多渠道抓取工程相关 AI 知识。

数据源：
  英文：HN、RSS（simonwillison/the_gradient/devto/TDS/HuggingFace/DeepLearning.AI）
        arXiv cs.CL/cs.LG/cs.AI、OpenAI Blog、Meta AI Blog、Papers with Code
        MIT Tech Review、Wired
  中文：掘金 AI、InfoQ AI、机器之心、量子位
  特殊：Claude Changelog、Reddit（需代理）

每条 item 格式：
{
    "id": str,          # 唯一标识（URL hash）
    "title": str,
    "url": str,
    "source": str,
    "published": str,   # ISO8601
    "snippet": str,     # 原文摘要（前 500 字符）
}
"""
import hashlib
import logging
import re
import time
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ai-knowledge-fetcher/1.0)"
}

# 关键词过滤：标题包含这些词才纳入候选（中英文均覆盖）
AI_KEYWORDS = re.compile(
    r"claude|llm|gpt|agent|mcp|context|prompt|reasoning|memory|rag|"
    r"embedding|fine.?tun|ai\b|anthropic|openai|gemini|mistral|harness|"
    r"agentic|workflow|tool.?use|function.?call|chain.?of.?thought|"
    r"transformer|diffusion|vector|retrieval|inference|"
    r"大模型|语言模型|智能体|提示词|推理|微调|向量|检索|部署|量化|"
    r"hugging.?face|langchain|llamaindex|ollama|vllm|sglang|"
    r"multimodal|vision|speech|tts|whisper|stable.?diffusion|"
    r"benchmark|evaluation|alignment|rlhf|dpo|lora|qlora",
    re.IGNORECASE,
)


def _make_id(url: str) -> str:
    return hashlib.md5(url.encode()).hexdigest()[:12]


def _truncate(text: str, n: int = 500) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:n] + ("..." if len(text) > n else "")


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text or "")


# ── Hacker News (Algolia API) ─────────────────────────────────────────────────

HN_API = "https://hn.algolia.com/api/v1/search"

def fetch_hackernews(days: int = 1, max_items: int = 30) -> List[Dict]:
    """抓取 HN 近 N 天内 AI 相关的高分故事（points ≥ 50）。"""
    since_ts = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())
    params = {
        "tags": "story",
        "numericFilters": f"created_at_i>{since_ts},points>50",
        "hitsPerPage": 100,
        "query": "AI LLM agent claude prompt",
    }
    try:
        resp = requests.get(HN_API, params=params, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        hits = resp.json().get("hits", [])
    except Exception as e:
        logger.warning(f"HN fetch failed: {e}")
        return []

    items = []
    for h in hits:
        title = h.get("title", "")
        if not AI_KEYWORDS.search(title):
            continue
        url = h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}"
        items.append({
            "id": _make_id(url),
            "title": title,
            "url": url,
            "source": "hackernews",
            "published": h.get("created_at", ""),
            "snippet": _truncate(h.get("story_text") or ""),
            "score_hint": h.get("points", 0),
        })
        if len(items) >= max_items:
            break

    logger.info(f"HN: {len(items)} AI-related stories")
    return items


# ── RSS feeds ─────────────────────────────────────────────────────────────────

RSS_FEEDS = [
    # 英文工程博客
    ("https://simonwillison.net/atom/entries/", "simonwillison"),
    ("https://thegradient.pub/rss/", "the_gradient"),
    ("https://dev.to/feed/tag/ai", "devto_ai"),
    ("https://towardsdatascience.com/feed", "towards_data_science"),
    # DeepLearning.AI The Batch（feed 路径需确认）
    ("https://www.deeplearning.ai/the-batch/rss/", "deeplearning_ai"),
    # MIT Technology Review AI
    ("https://www.technologyreview.com/feed/", "mit_tech_review"),
    # Wired AI section
    ("https://www.wired.com/feed/tag/ai/latest/rss", "wired_ai"),
    # HuggingFace Blog（服务器需翻墙，失败时跳过）
    ("https://huggingface.co/blog/feed.xml", "huggingface_blog"),
]

def _parse_rss(xml_text: str, source: str, days: int) -> List[Dict]:
    """轻量级 RSS/Atom 解析（不依赖 feedparser）。"""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    items = []

    entry_pattern = re.compile(
        r"<(?:item|entry)>(.*?)</(?:item|entry)>", re.DOTALL
    )
    title_re = re.compile(r"<title[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", re.DOTALL)
    link_re = re.compile(r"<link[^>]*>(?:<!\[CDATA\[)?(https?://[^\s<\"]+)(?:\]\]>)?</link>|<link[^>]+href=[\"'](https?://[^\"']+)[\"']", re.DOTALL)
    date_re = re.compile(r"<(?:pubDate|published|updated)[^>]*>(.*?)</(?:pubDate|published|updated)>", re.DOTALL)
    summary_re = re.compile(r"<(?:description|summary|content)[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</(?:description|summary|content)>", re.DOTALL)

    for m in entry_pattern.finditer(xml_text):
        block = m.group(1)

        t = title_re.search(block)
        title = re.sub(r"<[^>]+>", "", t.group(1)).strip() if t else ""
        if not title or not AI_KEYWORDS.search(title):
            continue

        lm = link_re.search(block)
        url = (lm.group(1) or lm.group(2) or "").strip() if lm else ""
        if not url:
            continue

        dm = date_re.search(block)
        pub_raw = dm.group(1).strip() if dm else ""
        try:
            for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ"):
                try:
                    pub_dt = datetime.strptime(pub_raw.strip(), fmt)
                    if pub_dt.tzinfo is None:
                        pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                    break
                except ValueError:
                    continue
            else:
                pub_dt = datetime.now(timezone.utc)
        except Exception:
            pub_dt = datetime.now(timezone.utc)

        if pub_dt < cutoff:
            continue

        sm = summary_re.search(block)
        raw_summary = sm.group(1) if sm else ""
        snippet = _truncate(_strip_html(raw_summary))

        items.append({
            "id": _make_id(url),
            "title": title,
            "url": url,
            "source": source,
            "published": pub_dt.isoformat(),
            "snippet": snippet,
        })

    return items


def fetch_rss_feeds(days: int = 2, max_per_feed: int = 10) -> List[Dict]:
    """抓取所有 RSS 源的近期 AI 文章。"""
    all_items = []
    for feed_url, source in RSS_FEEDS:
        try:
            resp = requests.get(feed_url, headers=HEADERS, timeout=10)
            resp.raise_for_status()
            items = _parse_rss(resp.text, source, days)[:max_per_feed]
            logger.info(f"RSS [{source}]: {len(items)} items")
            all_items.extend(items)
        except Exception as e:
            logger.warning(f"RSS [{source}] fetch failed: {e}")
        time.sleep(0.3)
    return all_items


# ── Claude Changelog ──────────────────────────────────────────────────────────

def fetch_claude_changelog(days: int = 14) -> List[Dict]:
    """抓取 Anthropic news 页面，提取近期 Claude 相关文章。"""
    try:
        resp = requests.get(
            "https://www.anthropic.com/news",
            headers=HEADERS, timeout=10
        )
        resp.raise_for_status()
        html = resp.text

        link_blocks = re.findall(
            r'<a[^>]+href="(/news/[^"]+)"[^>]*>(.*?)</a>',
            html, re.DOTALL
        )
        items = []
        seen_urls = set()
        for href, inner in link_blocks:
            if href in seen_urls:
                continue
            title_m = re.search(r'<h[1-6][^>]*>(.*?)</h[1-6]>', inner, re.DOTALL)
            if not title_m:
                plain = re.sub(r"<[^>]+>", " ", inner).strip()
                title = re.sub(r"\s+", " ", plain)[:120]
            else:
                title = re.sub(r"<[^>]+>", "", title_m.group(1)).strip()
            if not title or len(title) < 10:
                continue
            url = f"https://www.anthropic.com{href}"
            seen_urls.add(href)
            items.append({
                "id": _make_id(url),
                "title": title,
                "url": url,
                "source": "claude_changelog",
                "published": datetime.now(timezone.utc).isoformat(),
                "snippet": "",
            })
            if len(items) >= 10:
                break

        logger.info(f"Claude Changelog: {len(items)} items")
        return items
    except Exception as e:
        logger.warning(f"Claude Changelog fetch failed: {e}")
        return []


# ── arXiv (cs.CL / cs.LG / cs.AI) ────────────────────────────────────────────

ARXIV_CATEGORIES = ["cs.CL", "cs.LG", "cs.AI"]

def fetch_arxiv(days: int = 1, max_per_cat: int = 15) -> List[Dict]:
    """
    通过 arXiv Atom feed 抓取近期论文。
    使用 export.arxiv.org/rss/ 端点，每类取最新论文。
    """
    all_items = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=days + 1)  # arxiv 更新有延迟

    for cat in ARXIV_CATEGORIES:
        url = f"https://export.arxiv.org/rss/{cat}"
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            xml = resp.text

            # arXiv RSS 格式：<item> 包含 <title>, <link>, <description>
            entry_re = re.compile(r"<item>(.*?)</item>", re.DOTALL)
            title_re = re.compile(r"<title>(.*?)</title>", re.DOTALL)
            link_re = re.compile(r"<link>(https?://[^\s<]+)</link>")
            desc_re = re.compile(r"<description>(.*?)</description>", re.DOTALL)

            count = 0
            for m in entry_re.finditer(xml):
                block = m.group(1)
                t = title_re.search(block)
                if not t:
                    continue
                # arXiv title 格式：  "Paper Title. (arXiv:2401.12345v1 [cs.CL])"
                title_raw = re.sub(r"<[^>]+>", "", t.group(1)).strip()
                title = re.sub(r"\s*\(arXiv:[^\)]+\)\s*$", "", title_raw).strip()
                if not title or not AI_KEYWORDS.search(title):
                    continue

                lm = link_re.search(block)
                paper_url = lm.group(1).strip() if lm else ""
                if not paper_url:
                    continue

                dm = desc_re.search(block)
                abstract = _truncate(_strip_html(dm.group(1))) if dm else ""

                all_items.append({
                    "id": _make_id(paper_url),
                    "title": title,
                    "url": paper_url,
                    "source": f"arxiv_{cat.replace('.', '_').lower()}",
                    "published": datetime.now(timezone.utc).isoformat(),
                    "snippet": abstract,
                })
                count += 1
                if count >= max_per_cat:
                    break

            logger.info(f"arXiv [{cat}]: {count} items")
        except Exception as e:
            logger.warning(f"arXiv [{cat}] fetch failed: {e}")
        time.sleep(0.5)

    return all_items


# ── OpenAI Blog ───────────────────────────────────────────────────────────────

def fetch_openai_blog(days: int = 14) -> List[Dict]:
    """抓取 OpenAI blog，解析 sitemap 或直接抓 RSS。"""
    # OpenAI 有 RSS feed
    try:
        resp = requests.get("https://openai.com/blog/rss.xml", headers=HEADERS, timeout=10)
        resp.raise_for_status()
        items = _parse_rss(resp.text, "openai_blog", days)
        logger.info(f"OpenAI Blog: {len(items)} items")
        return items[:8]
    except Exception as e:
        logger.warning(f"OpenAI Blog RSS failed: {e}")

    # fallback：抓 HTML
    try:
        resp = requests.get("https://openai.com/blog", headers=HEADERS, timeout=10)
        resp.raise_for_status()
        html = resp.text
        links = re.findall(r'href="(/blog/[a-z0-9\-]+)"', html)
        items = []
        seen = set()
        for href in links:
            if href in seen or href == "/blog":
                continue
            seen.add(href)
            slug = href.split("/")[-1]
            title = slug.replace("-", " ").title()
            url = f"https://openai.com{href}"
            if AI_KEYWORDS.search(title):
                items.append({
                    "id": _make_id(url),
                    "title": title,
                    "url": url,
                    "source": "openai_blog",
                    "published": datetime.now(timezone.utc).isoformat(),
                    "snippet": "",
                })
            if len(items) >= 8:
                break
        logger.info(f"OpenAI Blog (HTML): {len(items)} items")
        return items
    except Exception as e:
        logger.warning(f"OpenAI Blog fetch failed: {e}")
        return []


# ── Meta AI Blog ──────────────────────────────────────────────────────────────

def fetch_meta_ai_blog(days: int = 14) -> List[Dict]:
    """抓取 Meta AI blog。"""
    try:
        resp = requests.get("https://ai.meta.com/blog/", headers=HEADERS, timeout=10)
        resp.raise_for_status()
        html = resp.text
        # Meta AI blog 链接格式：/blog/xxx/
        links = re.findall(r'href="(/blog/[a-z0-9\-]+/?)"', html)
        items = []
        seen = set()
        for href in links:
            href = href.rstrip("/")
            if href in seen or href == "/blog":
                continue
            seen.add(href)
            slug = href.split("/")[-1]
            title = slug.replace("-", " ").title()
            url = f"https://ai.meta.com{href}/"
            if AI_KEYWORDS.search(title):
                items.append({
                    "id": _make_id(url),
                    "title": title,
                    "url": url,
                    "source": "meta_ai_blog",
                    "published": datetime.now(timezone.utc).isoformat(),
                    "snippet": "",
                })
            if len(items) >= 8:
                break
        logger.info(f"Meta AI Blog: {len(items)} items")
        return items
    except Exception as e:
        logger.warning(f"Meta AI Blog fetch failed: {e}")
        return []


# ── 掘金 AI ───────────────────────────────────────────────────────────────────

def fetch_juejin_ai(days: int = 1, max_items: int = 20) -> List[Dict]:
    """
    抓取掘金 AI 板块热门文章。
    使用掘金公开 API（无需认证）。
    """
    url = "https://api.juejin.cn/recommend_api/v1/article/recommend_cate_feed"
    payload = {
        "id_type": 2,
        "sort_type": 200,  # 热门排序
        "cate_id": "6809637773935378440",  # 人工智能分类 id
        "cursor": "0",
        "limit": 20,
    }
    try:
        resp = requests.post(url, json=payload, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        articles = data.get("data", [])
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        items = []
        for art in articles:
            info = art.get("article_info", {})
            title = info.get("title", "").strip()
            if not title or not AI_KEYWORDS.search(title):
                continue
            article_id = info.get("article_id", "")
            if not article_id:
                continue
            article_url = f"https://juejin.cn/post/{article_id}"
            ctime = info.get("ctime", "0")
            try:
                pub_dt = datetime.fromtimestamp(int(ctime), tz=timezone.utc)
            except Exception:
                pub_dt = datetime.now(timezone.utc)
            if pub_dt < cutoff:
                continue
            brief = info.get("brief_content", "") or info.get("content", "")
            items.append({
                "id": _make_id(article_url),
                "title": title,
                "url": article_url,
                "source": "juejin_ai",
                "published": pub_dt.isoformat(),
                "snippet": _truncate(brief),
                "score_hint": info.get("digg_count", 0),
            })
            if len(items) >= max_items:
                break
        logger.info(f"掘金 AI: {len(items)} items")
        return items
    except Exception as e:
        logger.warning(f"掘金 AI fetch failed: {e}")
        return []


# ── InfoQ AI ──────────────────────────────────────────────────────────────────

def fetch_infoq_ai(days: int = 3, max_items: int = 15) -> List[Dict]:
    """抓取 InfoQ AI 板块文章（RSS）。"""
    feeds = [
        ("https://www.infoq.cn/feed?type=1&typeId=35", "infoq_ai"),   # AI 专题
        ("https://www.infoq.cn/feed?type=1&typeId=1003", "infoq_aifront"),  # AI 前线
    ]
    all_items = []
    for feed_url, source in feeds:
        try:
            resp = requests.get(feed_url, headers=HEADERS, timeout=10)
            resp.raise_for_status()
            items = _parse_rss(resp.text, source, days)[:max_items]
            # InfoQ 标题不一定含关键词，放宽限制：只要是 AI 板块内容就收录
            if not items:
                # fallback：不过滤关键词，直接取最新
                items = _parse_rss_no_filter(resp.text, source, days)[:max_items]
            logger.info(f"InfoQ [{source}]: {len(items)} items")
            all_items.extend(items)
        except Exception as e:
            logger.warning(f"InfoQ [{source}] fetch failed: {e}")
        time.sleep(0.3)
    return all_items


def _parse_rss_no_filter(xml_text: str, source: str, days: int) -> List[Dict]:
    """不做关键词过滤的 RSS 解析（用于已确定是 AI 板块的源）。"""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    items = []
    entry_pattern = re.compile(r"<(?:item|entry)>(.*?)</(?:item|entry)>", re.DOTALL)
    title_re = re.compile(r"<title[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", re.DOTALL)
    link_re = re.compile(r"<link[^>]*>(?:<!\[CDATA\[)?(https?://[^\s<\"]+)(?:\]\]>)?</link>|<link[^>]+href=[\"'](https?://[^\"']+)[\"']", re.DOTALL)
    date_re = re.compile(r"<(?:pubDate|published|updated)[^>]*>(.*?)</(?:pubDate|published|updated)>", re.DOTALL)
    summary_re = re.compile(r"<(?:description|summary|content)[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</(?:description|summary|content)>", re.DOTALL)

    for m in entry_pattern.finditer(xml_text):
        block = m.group(1)
        t = title_re.search(block)
        title = re.sub(r"<[^>]+>", "", t.group(1)).strip() if t else ""
        if not title or len(title) < 5:
            continue
        lm = link_re.search(block)
        url = (lm.group(1) or lm.group(2) or "").strip() if lm else ""
        if not url:
            continue
        dm = date_re.search(block)
        pub_raw = dm.group(1).strip() if dm else ""
        try:
            for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ"):
                try:
                    pub_dt = datetime.strptime(pub_raw.strip(), fmt)
                    if pub_dt.tzinfo is None:
                        pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                    break
                except ValueError:
                    continue
            else:
                pub_dt = datetime.now(timezone.utc)
        except Exception:
            pub_dt = datetime.now(timezone.utc)
        if pub_dt < cutoff:
            continue
        sm = summary_re.search(block)
        raw_summary = sm.group(1) if sm else ""
        snippet = _truncate(_strip_html(raw_summary))
        items.append({
            "id": _make_id(url),
            "title": title,
            "url": url,
            "source": source,
            "published": pub_dt.isoformat(),
            "snippet": snippet,
        })
    return items


# ── 机器之心 / 量子位 ─────────────────────────────────────────────────────────

CN_AI_MEDIA_FEEDS = [
    # 量子位（有效 RSS）
    ("https://www.qbitai.com/feed", "qbitai"),
    # 机器之心（RSS 已下线，改用其他方式，暂时跳过）
    # ("https://www.jiqizhixin.com/rss", "jiqizhixin"),
]

def fetch_cn_ai_media(days: int = 2, max_per_feed: int = 10) -> List[Dict]:
    """抓取机器之心、量子位等中文 AI 媒体 RSS。"""
    all_items = []
    for feed_url, source in CN_AI_MEDIA_FEEDS:
        try:
            resp = requests.get(feed_url, headers=HEADERS, timeout=10)
            resp.raise_for_status()
            # 这些媒体全是 AI 内容，不做关键词过滤
            items = _parse_rss_no_filter(resp.text, source, days)[:max_per_feed]
            logger.info(f"中文媒体 [{source}]: {len(items)} items")
            all_items.extend(items)
        except Exception as e:
            logger.warning(f"中文媒体 [{source}] fetch failed: {e}")
        time.sleep(0.3)
    return all_items


# ── Reddit (免认证 JSON API) ──────────────────────────────────────────────────

REDDIT_SUBREDDITS = [
    "ClaudeAI",
    "LocalLLaMA",
    "MachineLearning",
    "artificial",
]

def fetch_reddit(days: int = 1, max_per_sub: int = 10, proxy: Optional[str] = None) -> List[Dict]:
    """抓取 Reddit 各子版块热帖（需代理）。"""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    all_items = []
    reddit_headers = {"User-Agent": "ai-knowledge-bot/1.0 (by /u/ai_knowledge_reader)"}
    proxies = {"http": proxy, "https": proxy} if proxy else None

    for sub in REDDIT_SUBREDDITS:
        url = f"https://www.reddit.com/r/{sub}/hot.json?limit=25"
        try:
            resp = requests.get(url, headers=reddit_headers, timeout=10, proxies=proxies)
            resp.raise_for_status()
            data = resp.json()
            posts = data.get("data", {}).get("children", [])
            count = 0
            for post in posts:
                p = post.get("data", {})
                title = p.get("title", "").strip()
                if not title or not AI_KEYWORDS.search(title):
                    continue
                created_utc = p.get("created_utc", 0)
                pub_dt = datetime.fromtimestamp(created_utc, tz=timezone.utc)
                if pub_dt < cutoff:
                    continue
                permalink = p.get("permalink", "")
                post_url = p.get("url") or f"https://www.reddit.com{permalink}"
                if "reddit.com" in post_url and permalink:
                    post_url = f"https://www.reddit.com{permalink}"
                snippet = _truncate(p.get("selftext") or p.get("title", ""))
                all_items.append({
                    "id": _make_id(post_url),
                    "title": title,
                    "url": post_url,
                    "source": f"reddit_r_{sub.lower()}",
                    "published": pub_dt.isoformat(),
                    "snippet": snippet,
                    "score_hint": p.get("score", 0),
                })
                count += 1
                if count >= max_per_sub:
                    break
            logger.info(f"Reddit r/{sub}: {count} items")
        except Exception as e:
            logger.warning(f"Reddit r/{sub} fetch failed: {e}")
        time.sleep(1)

    return all_items


# ── 聚合入口 ──────────────────────────────────────────────────────────────────

def fetch_all_knowledge(days: int = 1, include_reddit: bool = True, **kwargs) -> List[Dict]:
    """抓取所有源，合并去重，返回候选知识列表。"""
    all_items = []

    # 英文源
    all_items.extend(fetch_hackernews(days=days))
    all_items.extend(fetch_rss_feeds(days=max(days, 2)))
    all_items.extend(fetch_claude_changelog(days=7))
    all_items.extend(fetch_arxiv(days=max(days, 1)))
    all_items.extend(fetch_openai_blog(days=14))
    all_items.extend(fetch_meta_ai_blog(days=14))

    # 中文源
    all_items.extend(fetch_juejin_ai(days=max(days, 1)))
    all_items.extend(fetch_infoq_ai(days=max(days, 3)))
    all_items.extend(fetch_cn_ai_media(days=max(days, 2)))

    # Reddit（需代理）
    if include_reddit:
        import os
        reddit_proxy = (
            kwargs.get("reddit_proxy")
            or os.environ.get("REDDIT_PROXY")
            or os.environ.get("https_proxy")
            or os.environ.get("HTTPS_PROXY")
        )
        all_items.extend(fetch_reddit(days=max(days, 1), proxy=reddit_proxy))

    # URL 去重
    seen = set()
    unique = []
    for item in all_items:
        if item["id"] not in seen:
            seen.add(item["id"])
            unique.append(item)

    logger.info(f"Total knowledge candidates: {len(unique)}")
    return unique
