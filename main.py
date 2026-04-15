#!/usr/bin/env python3
"""
GitHub AI 热榜推送工具
用法：python3 main.py --mode daily|weekly|both [--config config.yaml]

作为独立脚本运行，通过飞书机器人的 lark-oapi 发送消息。
依赖：飞书机器人目录中的 config.py（FEISHU_APP_ID, FEISHU_APP_SECRET, SCHEDULER_OWNER_OPEN_ID）
"""
import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

# 将飞书机器人目录加入 sys.path 以复用 config.py 和 lark-oapi
FEISHU_BOT_DIR = Path(__file__).parent.parent / "tools/claude/feishu-bot"
if FEISHU_BOT_DIR.exists():
    sys.path.insert(0, str(FEISHU_BOT_DIR))

from config_loader import load_config
from fetchers.trending import fetch_trending
from fetchers.star_total import fetch_star_total
from fetchers.star_increment import fetch_star_increment
from summarizer.claude_summarizer import summarize_projects
from report.builder import build_feishu_cards

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


def _send_cards(cards: list, cfg: dict) -> None:
    """通过 lark-oapi 发送飞书卡片列表。"""
    try:
        import lark_oapi as lark
        from lark_oapi.api.im.v1 import CreateMessageRequest, CreateMessageRequestBody
        from config import FEISHU_APP_ID, FEISHU_APP_SECRET, SCHEDULER_OWNER_OPEN_ID
    except ImportError:
        logger.error("lark_oapi not available or feishu-bot config not found. "
                     "Falling back to Webhook mode.")
        _send_cards_webhook(cards, cfg)
        return

    if not SCHEDULER_OWNER_OPEN_ID:
        logger.error("SCHEDULER_OWNER_OPEN_ID not configured in feishu-bot/.env")
        return

    client = (
        lark.Client.builder()
        .app_id(FEISHU_APP_ID)
        .app_secret(FEISHU_APP_SECRET)
        .log_level(lark.LogLevel.WARNING)
        .build()
    )

    for i, card in enumerate(cards):
        body = (
            CreateMessageRequestBody.builder()
            .receive_id(SCHEDULER_OWNER_OPEN_ID)
            .msg_type("interactive")
            .content(json.dumps(card))
            .build()
        )
        req = (
            CreateMessageRequest.builder()
            .receive_id_type("open_id")
            .request_body(body)
            .build()
        )
        resp = client.im.v1.message.create(req)
        if resp.success():
            logger.info(f"Card {i+1}/{len(cards)} sent successfully")
        else:
            logger.error(f"Failed to send card {i+1}: code={resp.code} msg={resp.msg}")


def _send_cards_webhook(cards: list, cfg: dict) -> None:
    """Fallback: 通过 Webhook 发送（飞书 Webhook 不支持 interactive card，改为 text 摘要）。"""
    import requests as req
    webhook_url = cfg.get("feishu", {}).get("webhook_url", "")
    if not webhook_url:
        logger.error("No webhook_url configured, cannot send")
        return
    for card in cards:
        # 提取卡片文本内容作为 text 消息发送
        content = card.get("elements", [{}])[0].get("text", {}).get("content", "")
        payload = {"msg_type": "text", "content": {"text": content[:4000]}}
        try:
            resp = req.post(webhook_url, json=payload, timeout=10)
            resp.raise_for_status()
        except Exception as e:
            logger.error(f"Webhook send failed: {e}")


def run(mode: str, cfg: dict) -> None:
    gh = cfg["github"]
    cl = cfg["claude"]
    rp = cfg["report"]

    date_str = datetime.now().strftime("%Y/%m/%d")
    since = "weekly" if mode == "weekly" else "daily"

    logger.info(f"=== 开始抓取 {mode} 数据 ({date_str}) ===")

    logger.info("抓取 Trending 榜...")
    trending = fetch_trending(since=since, github_token=gh["token"], top_n=rp["top_n"])
    logger.info(f"  Trending: {len(trending)} 条")

    logger.info("抓取 Star 增量榜...")
    increment = fetch_star_increment(
        github_token=gh["token"], top_n=rp["top_n"],
        ai_topics=gh["ai_topics"], snapshots_dir="storage/snapshots"
    )
    logger.info(f"  Star 增量: {len(increment)} 条")

    logger.info("抓取 总 Star 榜...")
    total = fetch_star_total(
        github_token=gh["token"], top_n=rp["top_n"], ai_topics=gh["ai_topics"]
    )
    logger.info(f"  总 Star: {len(total)} 条")

    # 合并去重，批量生成摘要
    all_projects = {p["full_name"]: p for p in trending + increment + total}
    logger.info(f"共 {len(all_projects)} 个唯一项目，生成摘要...")
    summarized = summarize_projects(
        projects=list(all_projects.values()),
        api_key=cl["api_key"],
        model=cl["model"],
        github_token=gh["token"],
        max_concurrent=cl["max_concurrent"],
        cache_ttl_hours=cl["summary_cache_ttl_hours"],
        summaries_dir="storage/summaries",
        readme_excerpt_chars=rp["readme_excerpt_chars"],
    )
    summary_map = {p["full_name"]: p.get("summary", "") for p in summarized}

    def enrich(projects):
        return [dict(p, summary=summary_map.get(p["full_name"], "")) for p in projects]

    trending = enrich(trending)
    increment = enrich(increment)
    total = enrich(total)

    logger.info("构建飞书卡片...")
    cards = build_feishu_cards(trending=trending, increment=increment,
                               total=total, mode=mode, date_str=date_str)
    logger.info(f"发送 {len(cards)} 张卡片...")
    _send_cards(cards, cfg)
    logger.info("=== 完成 ===")


def main():
    parser = argparse.ArgumentParser(description="GitHub AI 热榜推送工具")
    parser.add_argument("--mode", choices=["daily", "weekly", "both"], default="both")
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    cfg = load_config(args.config)

    if args.mode == "both":
        run("daily", cfg)
        run("weekly", cfg)
    else:
        run(args.mode, cfg)


if __name__ == "__main__":
    main()
