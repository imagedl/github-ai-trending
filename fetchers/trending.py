import logging
import re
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
    m = re.search(r"([\d]+\.?[\d]*)\s*k", text, re.IGNORECASE)
    if m:
        return int(float(m.group(1)) * 1000)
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
        name_tag = article.select_one("h2 a")
        if not name_tag:
            continue
        full_name = name_tag.get("href", "").strip("/")
        if not full_name or "/" not in full_name:
            continue

        desc_tag = article.select_one("p")
        description = desc_tag.get_text(strip=True) if desc_tag else ""

        if not _is_ai_related(description, full_name):
            continue

        total_stars = 0
        star_tag = article.select_one("a[href$='/stargazers']")
        if star_tag:
            total_stars = _parse_star_count(star_tag.get_text())

        stars_increment = 0
        for span in article.select("span"):
            text = span.get_text(strip=True)
            if "stars today" in text or "stars this week" in text or "stars this month" in text:
                stars_increment = _parse_star_count(text)
                break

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
