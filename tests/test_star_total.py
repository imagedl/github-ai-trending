import pytest
from unittest.mock import patch, MagicMock
from fetchers.star_total import fetch_star_total

MOCK_SEARCH_RESP = {
    "items": [
        {
            "full_name": "huggingface/transformers",
            "description": "Transformers: State-of-the-art ML",
            "html_url": "https://github.com/huggingface/transformers",
            "stargazers_count": 120000,
            "language": "Python",
            "topics": ["machine-learning", "nlp"],
        }
    ]
}

def test_fetch_star_total_returns_list():
    with patch("fetchers.star_total.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = MOCK_SEARCH_RESP
        mock_get.return_value = mock_resp
        results = fetch_star_total(github_token="test", top_n=20, ai_topics=["ai"])
    assert isinstance(results, list)
    assert len(results) == 1

def test_fetch_star_total_item_fields():
    with patch("fetchers.star_total.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = MOCK_SEARCH_RESP
        mock_get.return_value = mock_resp
        results = fetch_star_total(github_token="test", top_n=20, ai_topics=["ai"])
    assert len(results) > 0
    item = results[0]
    assert item["full_name"] == "huggingface/transformers"
    assert "description" in item
    assert "url" in item
    assert "total_stars" in item
    assert item["total_stars"] == 120000

def test_fetch_star_total_deduplicates():
    """多个 topic 查到同一个项目，结果中只出现一次。"""
    with patch("fetchers.star_total.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = MOCK_SEARCH_RESP
        mock_get.return_value = mock_resp
        results = fetch_star_total(github_token="test", top_n=20, ai_topics=["ai", "llm"])
    names = [r["full_name"] for r in results]
    assert len(names) == len(set(names)), "Duplicate entries found"
