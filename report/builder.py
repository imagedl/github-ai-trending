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


def build_feishu_cards(
    trending: List[Dict],
    increment: List[Dict],
    total: List[Dict],
    mode: str,
    date_str: str,
) -> List[Dict]:
    """
    构建飞书卡片列表，包含 Trending 榜、Star 增量榜、总 Star 榜三个部分。
    超过 28KB 时自动拆分为 2 条。
    mode: "daily" | "weekly"
    """
    label = "日报" if mode == "daily" else "周报"
    period = "今日" if mode == "daily" else "本周"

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
