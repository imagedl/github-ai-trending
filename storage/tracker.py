# storage/tracker.py
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List


SEEN_PATH = Path(__file__).parent / "seen_projects.json"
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
            # 同一天多次调用：直接用已有数据，不递增
            if entry["last_seen"] == date_str:
                proj = dict(proj,
                            seen_count=entry["count"],
                            trending_label="🚀 持续上升" if entry.get("consecutive_days", 0) >= TRENDING_THRESHOLD else "")
            else:
                new_count = entry["count"] + 1
                consecutive = entry.get("consecutive_days", 0)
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
