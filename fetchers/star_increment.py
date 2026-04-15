import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import requests

from fetchers.star_total import _search_repos

logger = logging.getLogger(__name__)


def save_snapshot(stars_map: Dict[str, int], snapshots_dir: str) -> None:
    """将 {full_name: star_count} 保存为带时间戳的快照文件。"""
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
    无历史快照时，所有项目增量为 0。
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
        time.sleep(0.1)

    prior = load_latest_snapshot(snapshots_dir)
    current_map = {item["full_name"]: item["total_stars"] for item in all_items}

    for item in all_items:
        fn = item["full_name"]
        prev = prior.get(fn, item["total_stars"])  # 无历史则增量 = 0
        item["stars_increment"] = item["total_stars"] - prev

    save_snapshot(current_map, snapshots_dir)

    all_items.sort(key=lambda x: x["stars_increment"], reverse=True)
    return all_items[:top_n]
