import json
from typing import Dict, List


def _format_stars(n: int) -> str:
    if n >= 1000:
        return f"{n/1000:.1f}k"
    return str(n)


def _render_project_list(projects: List[Dict], show_increment: bool) -> str:
    lines = []
    for i, proj in enumerate(projects, 1):
        if show_increment:
            stars_str = f"⭐ +{_format_stars(proj.get('stars_increment', 0))}"
        else:
            stars_str = f"⭐ {_format_stars(proj.get('total_stars', 0))}"
        lang = f"  🐍 {proj['language']}" if proj.get("language") else ""

        # 上榜次数和趋势标签
        seen_count = proj.get("seen_count")
        trending_label = proj.get("trending_label", "")
        meta_parts = []
        if seen_count and seen_count > 1:
            meta_parts.append(f"上榜 {seen_count} 次")
        if trending_label:
            meta_parts.append(trending_label)
        meta_str = f"  {'  '.join(meta_parts)}" if meta_parts else ""

        lines.append(f"**{i}. {proj['full_name']}**  {stars_str}{lang}{meta_str}")
        lines.append(f"🔗 {proj['url']}")
        if proj.get("summary"):
            lines.append(f"📝 {proj['summary']}")
        lines.append("")
    return "\n".join(lines)


def _render_project_elements(projects: List[Dict], show_increment: bool) -> List[Dict]:
    """每个项目渲染为独立的 div element，避免单 element 超长被飞书截断。"""
    elements = []
    for i, proj in enumerate(projects, 1):
        if show_increment:
            stars_str = f"⭐ +{_format_stars(proj.get('stars_increment', 0))}"
        else:
            stars_str = f"⭐ {_format_stars(proj.get('total_stars', 0))}"
        lang = f"  🐍 {proj['language']}" if proj.get("language") else ""

        seen_count = proj.get("seen_count")
        trending_label = proj.get("trending_label", "")
        meta_parts = []
        if seen_count and seen_count > 1:
            meta_parts.append(f"上榜 {seen_count} 次")
        if trending_label:
            meta_parts.append(trending_label)
        meta_str = f"  {'  '.join(meta_parts)}" if meta_parts else ""

        lines = [f"**{i}. {proj['full_name']}**  {stars_str}{lang}{meta_str}"]
        lines.append(f"🔗 {proj['url']}")
        if proj.get("summary"):
            lines.append(f"📝 {proj['summary']}")

        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": "\n".join(lines)},
        })
    return elements


def _section_element(icon: str, title: str, body_text: str) -> list:
    """生成一个带醒目标题行的 section：标题用独立 div element，正文单独 element。"""
    return [
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"**{icon} {title}**",
            },
        },
        {"tag": "hr"},
        {
            "tag": "div",
            "text": {"tag": "lark_md", "content": body_text},
        },
    ]


def _section_elements(icon: str, title: str, project_elements: List[Dict]) -> list:
    """生成带标题的 section，每个项目独立 element，避免单 element 超长。"""
    header = {
        "tag": "div",
        "text": {"tag": "lark_md", "content": f"**{icon} {title}**"},
    }
    return [header, {"tag": "hr"}] + project_elements


def _make_card_multi(header_text: str, elements: list) -> Dict:
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": header_text},
            "template": "blue",
        },
        "elements": elements,
    }


def _make_card(header_text: str, body_text: str) -> Dict:
    """兼容旧接口：单 body 文本卡片。"""
    return _make_card_multi(header_text, [
        {"tag": "div", "text": {"tag": "lark_md", "content": body_text}},
    ])


SOURCE_LABEL = {
    # 英文
    "hackernews": "Hacker News",
    "simonwillison": "Simon Willison",
    "the_gradient": "The Gradient",
    "devto_ai": "DEV.to AI",
    "towards_data_science": "Towards Data Science",
    "huggingface_blog": "HuggingFace Blog",
    "deeplearning_ai": "DeepLearning.AI",
    "mit_tech_review": "MIT Tech Review",
    "wired_ai": "Wired AI",
    "papers_with_code": "Papers With Code",
    "openai_blog": "OpenAI Blog",
    "meta_ai_blog": "Meta AI Blog",
    "anthropic_blog": "Anthropic Blog",
    "claude_changelog": "Claude Changelog",
    # arXiv
    "arxiv_cs_cl": "arXiv cs.CL",
    "arxiv_cs_lg": "arXiv cs.LG",
    "arxiv_cs_ai": "arXiv cs.AI",
    # 中文
    "juejin_ai": "掘金 AI",
    "infoq_ai": "InfoQ AI",
    "infoq_aifront": "InfoQ AI 前线",
    "jiqizhixin": "机器之心",
    "qbitai": "量子位",
}


def build_knowledge_card(items: List[Dict], date_str: str) -> Dict:
    """构建 AI 每日小知识飞书卡片（独立一条消息）。"""
    elements = [
        {
            "tag": "div",
            "text": {"tag": "lark_md", "content": "**💡 今日 AI 工程小知识**"},
        },
        {"tag": "hr"},
    ]

    for i, item in enumerate(items, 1):
        score = item.get("final_score", 0)
        source = SOURCE_LABEL.get(item.get("source", ""), item.get("source", ""))
        title = item.get("title", "")
        url = item.get("url", "")
        insight = item.get("insight", "").strip()
        snippet = item.get("snippet", "").strip()

        # 核心洞察优先，没有时截取 snippet
        body = insight if insight else (snippet[:120] + "..." if len(snippet) > 120 else snippet)

        lines = [
            f"**{i}. {title}**  ⭐ {score:.1f}分  📰 {source}",
            f"🔗 {url}",
        ]
        if body:
            lines.append(f"💬 {body}")

        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": "\n".join(lines)},
        })

    return _make_card_multi(f"💡 AI 工程小知识 · {date_str}", elements)


def build_feishu_cards(
    trending: List[Dict],
    increment: List[Dict],
    total: List[Dict],
    mode: str,
    date_str: str,
    prev_names: List[str] = [],
) -> List[Dict]:
    """
    构建飞书卡片列表，包含 Trending 榜、Star 增量榜、总 Star 榜三个部分。
    超过 28KB 时自动拆分为 2 条。
    mode: "daily" | "weekly"
    prev_names: 上次报告中出现过的项目名称，用于跨天去重（只展示新增项目）
    """
    label = "日报" if mode == "daily" else "周报"
    period = "今日" if mode == "daily" else "本周"

    # 跨天去重：仅日报模式过滤掉昨天已推送过的项目；周报播报全量一周榜单
    if mode == "daily":
        prev_set = set(prev_names)
        trending = [p for p in trending if p["full_name"] not in prev_set]
        increment = [p for p in increment if p["full_name"] not in prev_set]
        total = [p for p in total if p["full_name"] not in prev_set]

    # 同卡片内去重：Trending 榜中已出现在 Star 榜的项目只保留 Star 榜
    star_names = {p["full_name"] for p in increment} | {p["full_name"] for p in total}
    trending = [p for p in trending if p["full_name"] not in star_names]

    trending_elems = _render_project_elements(trending, show_increment=True)
    increment_elems = _render_project_elements(increment, show_increment=True)
    total_elems = _render_project_elements(total, show_increment=False)

    header = f"📊 GitHub AI 热榜 · {date_str} {label}"

    # 日报：只有 Trending + 增量榜；周报：额外附带总 Star 榜
    elements = (
        _section_elements("🔥", f"Trending 榜（{period}）", trending_elems)
        + [{"tag": "hr"}]
        + _section_elements("📈", f"Star 增量榜（{period}）", increment_elems)
    )
    if mode == "weekly":
        elements += [{"tag": "hr"}] + _section_elements("🏆", "总 Star 榜（Top 10）", total_elems)

    combined_card = _make_card_multi(header, elements)
    if len(json.dumps(combined_card, ensure_ascii=False).encode("utf-8")) <= 28 * 1024:
        return [combined_card]

    # 超限时拆为 2 条（周报才会触发）
    elements1 = (
        _section_elements("🔥", f"Trending 榜（{period}）", trending_elems)
        + [{"tag": "hr"}]
        + _section_elements("📈", f"Star 增量榜（{period}）", increment_elems)
    )
    elements2 = _section_elements("🏆", "总 Star 榜（Top 10）", total_elems)
    return [
        _make_card_multi(f"📊 {date_str} {label} — 🔥 Trending · 📈 增量榜", elements1),
        _make_card_multi(f"📊 {date_str} {label} — 🏆 总 Star 榜（Top 10）", elements2),
    ]
