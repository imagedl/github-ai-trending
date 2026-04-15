import json
import pytest
from report.builder import build_feishu_cards

TRENDING = [
    {"full_name": "openai/openai-python", "description": "OpenAI SDK",
     "url": "https://github.com/openai/openai-python", "stars_increment": 2100,
     "total_stars": 20000, "language": "Python",
     "summary": "官方 Python SDK，用于集成 OpenAI API，适合快速原型开发。"},
]
INCREMENT = [
    {"full_name": "huggingface/transformers", "description": "Transformers",
     "url": "https://github.com/huggingface/transformers", "stars_increment": 500,
     "total_stars": 120000, "language": "Python",
     "summary": "自然语言处理库，支持多种预训练模型，适合 NLP 任务开发。"},
]
TOTAL = [
    {"full_name": "pytorch/pytorch", "description": "Deep learning framework",
     "url": "https://github.com/pytorch/pytorch", "total_stars": 80000,
     "language": "Python",
     "summary": "深度学习框架，灵活易用，适合研究和生产环境的模型训练。"},
]

def test_build_cards_returns_list():
    cards = build_feishu_cards(trending=TRENDING, increment=INCREMENT, total=TOTAL,
                               mode="daily", date_str="2026/04/15")
    assert isinstance(cards, list)
    assert len(cards) >= 1

def test_build_cards_valid_json():
    cards = build_feishu_cards(trending=TRENDING, increment=INCREMENT, total=TOTAL,
                               mode="daily", date_str="2026/04/15")
    for card in cards:
        json.dumps(card)  # 不抛异常即通过

def test_build_cards_contains_project_info():
    # 日报模式包含 trending 和增量榜
    cards = build_feishu_cards(trending=TRENDING, increment=INCREMENT, total=TOTAL,
                               mode="daily", date_str="2026/04/15")
    full_text = json.dumps(cards, ensure_ascii=False)
    assert "openai/openai-python" in full_text
    assert "huggingface/transformers" in full_text
    # 周报模式包含总 star 榜
    cards_weekly = build_feishu_cards(trending=TRENDING, increment=INCREMENT, total=TOTAL,
                                      mode="weekly", date_str="2026/04/15")
    full_text_weekly = json.dumps(cards_weekly, ensure_ascii=False)
    assert "pytorch/pytorch" in full_text_weekly

def test_build_cards_weekly_mode():
    cards = build_feishu_cards(trending=TRENDING, increment=INCREMENT, total=TOTAL,
                               mode="weekly", date_str="2026/04/15")
    full_text = json.dumps(cards, ensure_ascii=False)
    assert "周报" in full_text


def test_render_project_with_seen_count():
    from report.builder import _render_project_list
    projects = [{
        "full_name": "owner/repo",
        "description": "desc",
        "url": "https://github.com/owner/repo",
        "stars_increment": 100,
        "total_stars": 1000,
        "language": "Python",
        "summary": "测试摘要",
        "seen_count": 3,
        "trending_label": "🚀 持续上升",
    }]
    output = _render_project_list(projects, show_increment=True)
    assert "上榜 3 次" in output
    assert "🚀 持续上升" in output

def test_render_project_no_seen_count():
    from report.builder import _render_project_list
    projects = [{
        "full_name": "owner/repo",
        "url": "https://github.com/owner/repo",
        "stars_increment": 50,
        "total_stars": 500,
    }]
    # 无 seen_count 字段时不应报错，且不含上榜信息
    output = _render_project_list(projects, show_increment=True)
    assert "上榜" not in output


def test_render_project_seen_count_1_not_shown():
    from report.builder import _render_project_list
    projects = [{
        "full_name": "owner/repo",
        "url": "https://github.com/owner/repo",
        "stars_increment": 50,
        "total_stars": 500,
        "seen_count": 1,
    }]
    output = _render_project_list(projects, show_increment=True)
    assert "上榜" not in output
