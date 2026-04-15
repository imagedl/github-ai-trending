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
        lines.append(f"**{i}. {proj['full_name']}**  {stars_str}{lang}")
        lines.append(f"🔗 {proj['url']}")
        if proj.get("summary"):
            lines.append(f"📝 {proj['summary']}")
        lines.append("")
    return "\n".join(lines)


def _make_card(header_text: str, body_text: str) -> Dict:
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": header_text},
            "template": "blue",
        },
        "elements": [
            {
                "tag": "div",
                "text": {"tag": "lark_md", "content": body_text},
            }
        ],
    }


def build_feishu_cards(
    trending: List[Dict],
    increment: List[Dict],
    total: List[Dict],
    mode: str,
    date_str: str,
) -> List[Dict]:
    """
    构建飞书卡片列表。
    超过 28KB 时自动拆分为 3 条（Trending / 增量 / 总榜各一条）。
    mode: "daily" | "weekly"
    返回飞书 interactive card 内容列表（直接作为 content 传入 lark-oapi）。
    """
    label = "日报" if mode == "daily" else "周报"
    period = "今日" if mode == "daily" else "本周"
    inc_period = "近 24h" if mode == "daily" else "近 7d"

    trending_body = _render_project_list(trending, show_increment=True)
    increment_body = _render_project_list(increment, show_increment=True)
    total_body = _render_project_list(total, show_increment=False)

    header = f"📊 GitHub AI 热榜 · {date_str} {label}"
    combined_body = (
        f"🔥 **Trending 榜（{period}）**\n\n{trending_body}\n\n"
        f"━━━\n\n📈 **Star 增量榜（{inc_period}）**\n\n{increment_body}\n\n"
        f"━━━\n\n🏆 **总 Star 榜**\n\n{total_body}"
    )

    combined_card = _make_card(header, combined_body)
    if len(json.dumps(combined_card, ensure_ascii=False).encode("utf-8")) <= 28 * 1024:
        return [combined_card]

    # 超限时拆为 3 条
    return [
        _make_card(f"📊 {date_str} {label} — 🔥 Trending 榜", trending_body),
        _make_card(f"📊 {date_str} {label} — 📈 Star 增量榜", increment_body),
        _make_card(f"📊 {date_str} {label} — 🏆 总 Star 榜", total_body),
    ]
