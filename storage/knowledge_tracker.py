"""
知识推送记录追踪器 — 防止重复推送同一条 knowledge item。

存储位置：storage/knowledge_sent.json
格式：{ "<item_id>": "<ISO日期>" }
"""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Dict

logger = logging.getLogger(__name__)

SENT_PATH = Path("storage/knowledge_sent.json")


def load_sent() -> Dict[str, str]:
    if not SENT_PATH.exists():
        return {}
    try:
        with open(SENT_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.warning(f"Failed to load knowledge_sent.json: {e}")
        return {}


def save_sent(sent: Dict[str, str]) -> None:
    SENT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(SENT_PATH, "w", encoding="utf-8") as f:
        json.dump(sent, f, ensure_ascii=False, indent=2)


def filter_unsent(items: List[Dict], sent: Dict[str, str]) -> List[Dict]:
    return [item for item in items if item["id"] not in sent]


def mark_sent(items: List[Dict], sent: Dict[str, str]) -> None:
    today = datetime.now().strftime("%Y-%m-%d")
    for item in items:
        sent[item["id"]] = today
