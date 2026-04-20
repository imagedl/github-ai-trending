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
FEISHU_BOT_DIR = Path(__file__).parent.parent / "feishu-bot"
if FEISHU_BOT_DIR.exists():
    sys.path.insert(0, str(FEISHU_BOT_DIR))

from config_loader import load_config
from fetchers.trending import fetch_trending
from fetchers.star_total import fetch_star_total
from fetchers.star_increment import fetch_star_increment
from fetchers.ai_knowledge import fetch_all_knowledge
from summarizer.claude_summarizer import summarize_projects
from summarizer.relevance_filter import filter_relevant
from summarizer.knowledge_scorer import score_and_filter
from report.builder import build_feishu_cards, build_knowledge_card
from storage.tracker import load_seen, save_seen, enrich_with_seen
from storage.knowledge_tracker import load_sent, save_sent, filter_unsent, mark_sent
import anthropic

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


def _send_cards(cards: list, cfg: dict) -> None:
    """通过 lark-oapi 发送飞书卡片列表，支持多目标（open_id / chat_id）。"""
    try:
        import lark_oapi as lark
        from lark_oapi.api.im.v1 import CreateMessageRequest, CreateMessageRequestBody
        from config import FEISHU_APP_ID, FEISHU_APP_SECRET, SCHEDULER_OWNER_OPEN_ID
    except ImportError:
        logger.error("lark_oapi not available or feishu-bot config not found. "
                     "Falling back to Webhook mode.")
        _send_cards_webhook(cards, cfg)
        return

    client = (
        lark.Client.builder()
        .app_id(FEISHU_APP_ID)
        .app_secret(FEISHU_APP_SECRET)
        .log_level(lark.LogLevel.WARNING)
        .build()
    )

    # 构建发送目标列表：优先使用 config.yaml 的 targets，否则回退到 SCHEDULER_OWNER_OPEN_ID
    targets = cfg.get("feishu", {}).get("targets", [])
    if not targets:
        if not SCHEDULER_OWNER_OPEN_ID:
            logger.error("No targets configured and SCHEDULER_OWNER_OPEN_ID not set")
            return
        targets = [{"type": "open_id", "id": SCHEDULER_OWNER_OPEN_ID}]

    for target in targets:
        receive_id_type = target["type"]
        receive_id = target["id"]
        logger.info(f"Sending {len(cards)} card(s) to {receive_id_type}={receive_id}")
        for i, card in enumerate(cards):
            body = (
                CreateMessageRequestBody.builder()
                .receive_id(receive_id)
                .msg_type("interactive")
                .content(json.dumps(card))
                .build()
            )
            req = (
                CreateMessageRequest.builder()
                .receive_id_type(receive_id_type)
                .request_body(body)
                .build()
            )
            resp = client.im.v1.message.create(req)
            if resp.success():
                logger.info(f"  Card {i+1}/{len(cards)} sent OK")
            else:
                logger.error(f"  Card {i+1} failed: code={resp.code} msg={resp.msg}")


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


def _report_path(mode: str) -> Path:
    return Path("storage/reports") / f"{mode}_latest.json"


def fetch_and_summarize(mode: str, cfg: dict) -> None:
    """阶段一：抓取数据、生成摘要、过滤，结果存本地。凌晨运行。"""
    gh = cfg["github"]
    cl = cfg["claude"]
    rp = cfg["report"]

    date_str = datetime.now().strftime("%Y/%m/%d")
    since = "weekly" if mode == "weekly" else "daily"

    logger.info(f"=== [fetch] 开始抓取 {mode} 数据 ({date_str}) ===")

    trending = fetch_trending(since=since, github_token=gh["token"], top_n=rp["top_n"])
    logger.info(f"  Trending: {len(trending)} 条")

    increment = fetch_star_increment(
        github_token=gh["token"], top_n=rp["top_n"],
        ai_topics=gh["ai_topics"], snapshots_dir="storage/snapshots"
    )
    logger.info(f"  Star 增量: {len(increment)} 条")

    total = fetch_star_total(
        github_token=gh["token"], top_n=rp["top_n"], ai_topics=gh["ai_topics"]
    )
    logger.info(f"  总 Star: {len(total)} 条")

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
        base_url=cl.get("base_url"),
    )
    summary_map = {p["full_name"]: p.get("summary", "") for p in summarized}

    def enrich(projects):
        return [dict(p, summary=summary_map.get(p["full_name"], "")) for p in projects]

    trending = enrich(trending)
    increment = enrich(increment)
    total = enrich(total)

    rf = rp.get("relevance_filter", {})
    if rf.get("enabled", True):
        top_n = rf.get("top_n", 10)
        # 构建 Claude client 用于 LLM 二次相关性判断
        client_kwargs = {"api_key": cl["api_key"]}
        if cl.get("base_url"):
            client_kwargs["base_url"] = cl["base_url"]
        relevance_client = anthropic.Anthropic(**client_kwargs)
        logger.info("对增量榜进行相关性过滤（LLM二次判断已启用）...")
        increment = filter_relevant(increment, top_n=top_n, client=relevance_client)
        logger.info("对总 Star 榜进行相关性过滤（LLM二次判断已启用）...")
        total = filter_relevant(total, top_n=top_n, client=relevance_client)

    # 加载 seen_projects，注入上榜次数/趋势标签，更新记录
    seen = load_seen()
    trending = enrich_with_seen(trending, seen, date_str)
    increment = enrich_with_seen(increment, seen, date_str)
    total = enrich_with_seen(total, seen, date_str)
    save_seen(seen)
    logger.info(f"seen_projects 已更新，共追踪 {len(seen)} 个项目")

    # 记录昨天报告中出现过的项目名称，供 push 时去重
    out = _report_path(mode)
    prev_names: list = []
    if out.exists():
        try:
            with open(out, "r", encoding="utf-8") as f:
                prev = json.load(f)
            if prev.get("date_str") != date_str:  # 确实是昨天/之前的报告
                prev_names = list({
                    p["full_name"]
                    for section in ("trending", "increment", "total")
                    for p in prev.get(section, [])
                })
        except Exception:
            pass

    # 存储中间结果
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(
            {"mode": mode, "date_str": date_str,
             "trending": trending, "increment": increment, "total": total,
             "prev_names": prev_names,
             "fetched_at": datetime.now().isoformat()},
            f, ensure_ascii=False,
        )
    logger.info(f"=== [fetch] 完成，结果已存储到 {out} ===")

    # 兜底检测：修复报告中所有"摘要生成失败"的条目
    repair_failed_summaries(mode, cfg)


def repair_failed_summaries(mode: str, cfg: dict) -> None:
    """扫描报告文件，对摘要生成失败的项目重新生成，并更新报告。"""
    from summarizer.claude_summarizer import FAILED_SUMMARY, summarize_projects as _sum_proj

    out = _report_path(mode)
    if not out.exists():
        return

    with open(out, "r", encoding="utf-8") as f:
        data = json.load(f)

    # 收集所有摘要失败的唯一项目
    all_sections = {
        "trending": data["trending"],
        "increment": data["increment"],
        "total": data["total"],
    }
    failed = {}
    for section, projects in all_sections.items():
        for p in projects:
            if p.get("summary") == FAILED_SUMMARY:
                failed[p["full_name"]] = p

    if not failed:
        logger.info(f"[repair] {mode}: 无摘要失败项目，跳过")
        return

    logger.info(f"[repair] {mode}: 发现 {len(failed)} 个摘要失败项目，重新生成...")

    cl = cfg["claude"]
    gh = cfg["github"]
    rp = cfg["report"]

    fixed = _sum_proj(
        projects=list(failed.values()),
        api_key=cl["api_key"],
        model=cl["model"],
        github_token=gh["token"],
        max_concurrent=cl["max_concurrent"],
        cache_ttl_hours=cl["summary_cache_ttl_hours"],
        summaries_dir="storage/summaries",
        readme_excerpt_chars=rp["readme_excerpt_chars"],
        base_url=cl.get("base_url"),
    )
    fixed_map = {p["full_name"]: p.get("summary", FAILED_SUMMARY) for p in fixed}

    still_failed = [name for name, s in fixed_map.items() if s == FAILED_SUMMARY]
    if still_failed:
        logger.warning(f"[repair] 仍有 {len(still_failed)} 个项目修复失败: {still_failed}")
    else:
        logger.info(f"[repair] 全部修复成功")

    # 更新报告中的摘要
    changed = False
    for section, projects in all_sections.items():
        for p in projects:
            if p["full_name"] in fixed_map:
                new_summary = fixed_map[p["full_name"]]
                if new_summary != p.get("summary"):
                    p["summary"] = new_summary
                    changed = True

    if changed:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        logger.info(f"[repair] 报告已更新: {out}")


def push_report(mode: str, cfg: dict, dry_run: bool = False) -> None:
    """阶段二：读取本地结果并推送飞书。早上 9:30 运行。"""
    out = _report_path(mode)
    if not out.exists():
        logger.error(f"找不到报告文件 {out}，请先运行 fetch 阶段")
        return

    with open(out, "r", encoding="utf-8") as f:
        data = json.load(f)

    logger.info(f"=== [push] 推送 {mode} 报告（数据时间: {data['fetched_at']}）===")
    cards = build_feishu_cards(
        trending=data["trending"], increment=data["increment"],
        total=data["total"], mode=data["mode"], date_str=data["date_str"],
        prev_names=data.get("prev_names", []),
    )

    if dry_run:
        logger.info(f"[dry-run] 共 {len(cards)} 张卡片，不实际发送：")
        for i, card in enumerate(cards, 1):
            print(f"\n--- Card {i} ---")
            print(json.dumps(card, ensure_ascii=False, indent=2))
        logger.info("=== [push] dry-run 完成 ===")
        return

    logger.info(f"发送 {len(cards)} 张卡片...")
    _send_cards(cards, cfg)
    logger.info("=== [push] 完成 ===")


def run(mode: str, cfg: dict, dry_run: bool = False) -> None:
    """兼容旧用法：抓取+推送一步完成。"""
    fetch_and_summarize(mode, cfg)
    push_report(mode, cfg, dry_run=dry_run)


_KNOWLEDGE_REPORT_PATH = Path("storage/reports/knowledge_latest.json")


def fetch_knowledge(cfg: dict) -> None:
    """知识抓取+评分阶段：从各源抓取，LLM 打分，存储候选结果。"""
    cl = cfg["claude"]
    date_str = datetime.now().strftime("%Y/%m/%d")

    logger.info("=== [knowledge fetch] 开始抓取 AI 知识 ===")
    kn = cfg.get("knowledge", {})
    raw_items = fetch_all_knowledge(
        days=1,
        include_reddit=True,
        reddit_proxy=kn.get("reddit_proxy", "") or None,
    )
    if not raw_items:
        logger.warning("[knowledge fetch] 未抓取到任何内容")
        return

    # 去掉已推送过的
    sent = load_sent()
    candidates = filter_unsent(raw_items, sent)
    logger.info(f"过滤已推送后剩余 {len(candidates)} 条候选")

    if not candidates:
        logger.info("[knowledge fetch] 无新内容，跳过评分")
        _KNOWLEDGE_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(_KNOWLEDGE_REPORT_PATH, "w", encoding="utf-8") as f:
            json.dump({"date_str": date_str, "items": [], "fetched_at": datetime.now().isoformat()}, f, ensure_ascii=False)
        return

    # 评分用独立的轻量模型（不走 thinking），默认 deepseek-v3.1
    score_model = kn.get("model", cl["model"])
    client_kwargs = {"api_key": cl["api_key"]}
    if cl.get("base_url"):
        client_kwargs["base_url"] = cl["base_url"]
    score_client = anthropic.Anthropic(**client_kwargs)

    scored = score_and_filter(
        candidates,
        client=score_client,
        model=score_model,
        threshold=kn.get("score_threshold", 7.0),
        top_n=kn.get("top_n", 3),
    )

    _KNOWLEDGE_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(_KNOWLEDGE_REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump({"date_str": date_str, "items": scored, "fetched_at": datetime.now().isoformat()}, f, ensure_ascii=False)
    logger.info(f"=== [knowledge fetch] 完成，{len(scored)} 条高质量知识已存储 ===")


def push_knowledge(cfg: dict, dry_run: bool = False) -> None:
    """知识推送阶段：读取评分结果，取 top N，构建卡片发送。"""
    if not _KNOWLEDGE_REPORT_PATH.exists():
        logger.error("找不到 knowledge_latest.json，请先运行 fetch 阶段")
        return

    with open(_KNOWLEDGE_REPORT_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    push_n = cfg.get("knowledge", {}).get("push_n", 2)
    items = data.get("items", [])[:push_n]
    date_str = data.get("date_str", datetime.now().strftime("%Y/%m/%d"))

    if not items:
        logger.info("[knowledge push] 无高质量知识可推送，跳过")
        return

    card = build_knowledge_card(items, date_str)

    if dry_run:
        logger.info(f"[dry-run] knowledge card ({len(items)} items):")
        print(json.dumps(card, ensure_ascii=False, indent=2))
        return

    _send_cards([card], cfg)

    # 标记为已推送
    sent = load_sent()
    mark_sent(items, sent)
    save_sent(sent)
    logger.info(f"=== [knowledge push] 完成，{len(items)} 条知识已推送并标记 ===")


def main():
    parser = argparse.ArgumentParser(description="GitHub AI 热榜推送工具")
    parser.add_argument("--mode", choices=["daily", "weekly", "both"], default="both")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument(
        "--stage", choices=["fetch", "push", "all"], default="all",
        help="fetch=只抓取存储, push=只推送, all=一步完成(默认)"
    )
    parser.add_argument(
        "--dry-run", action="store_true", default=False,
        help="dry-run 模式：只打印卡片 JSON，不实际推送飞书"
    )
    parser.add_argument(
        "--knowledge", action="store_true", default=False,
        help="知识推送模式：抓取+评分+推送 AI 每日小知识（独立于 GitHub 热榜）"
    )
    args = parser.parse_args()

    cfg = load_config(args.config)
    dry_run = args.dry_run

    if args.knowledge:
        if args.stage in ("fetch", "all"):
            fetch_knowledge(cfg)
        if args.stage in ("push", "all"):
            push_knowledge(cfg, dry_run=dry_run)
        return

    modes = ["daily", "weekly"] if args.mode == "both" else [args.mode]
    for m in modes:
        if args.stage == "fetch":
            fetch_and_summarize(m, cfg)
        elif args.stage == "push":
            push_report(m, cfg, dry_run=dry_run)
        else:
            run(m, cfg, dry_run=dry_run)


if __name__ == "__main__":
    main()
