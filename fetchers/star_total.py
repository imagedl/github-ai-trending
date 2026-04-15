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
            if resp.status_code in (403, 429):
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
        time.sleep(0.1)  # mock 时不实际等待

    all_items.sort(key=lambda x: x["total_stars"], reverse=True)
    return all_items[:top_n]
