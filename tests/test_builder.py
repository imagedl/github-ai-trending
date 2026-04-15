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
    cards = build_feishu_cards(trending=TRENDING, increment=INCREMENT, total=TOTAL,
                               mode="daily", date_str="2026/04/15")
    full_text = json.dumps(cards, ensure_ascii=False)
    assert "openai/openai-python" in full_text
    assert "huggingface/transformers" in full_text
    assert "pytorch/pytorch" in full_text

def test_build_cards_weekly_mode():
    cards = build_feishu_cards(trending=TRENDING, increment=INCREMENT, total=TOTAL,
                               mode="weekly", date_str="2026/04/15")
    full_text = json.dumps(cards, ensure_ascii=False)
    assert "周报" in full_text
