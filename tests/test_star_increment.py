import pytest
import json
import os
import tempfile
from unittest.mock import patch, MagicMock
from fetchers.star_increment import fetch_star_increment, save_snapshot, load_latest_snapshot

MOCK_ITEMS = [
    {"full_name": "openai/openai-python", "description": "OpenAI Python SDK",
     "html_url": "https://github.com/openai/openai-python",
     "stargazers_count": 20000, "language": "Python", "topics": ["ai"]},
    {"full_name": "huggingface/transformers", "description": "Transformers",
     "html_url": "https://github.com/huggingface/transformers",
     "stargazers_count": 120000, "language": "Python", "topics": ["nlp"]},
]

def test_save_and_load_snapshot():
    with tempfile.TemporaryDirectory() as tmpdir:
        save_snapshot({"openai/openai-python": 20000}, tmpdir)
        data = load_latest_snapshot(tmpdir)
    assert data == {"openai/openai-python": 20000}

def test_load_latest_snapshot_empty_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        data = load_latest_snapshot(tmpdir)
    assert data == {}

def test_fetch_star_increment_no_prior_snapshot():
    with tempfile.TemporaryDirectory() as tmpdir:
        with patch("fetchers.star_increment.requests.get") as mock_get:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"items": MOCK_ITEMS}
            mock_get.return_value = mock_resp
            results = fetch_star_increment(
                github_token="test", top_n=20,
                ai_topics=["ai"], snapshots_dir=tmpdir
            )
    assert isinstance(results, list)
    for item in results:
        assert "stars_increment" in item
        assert item["stars_increment"] == 0

def test_fetch_star_increment_with_prior_snapshot():
    """有先前快照时，增量应正确计算。"""
    with tempfile.TemporaryDirectory() as tmpdir:
        # 先保存快照（模拟昨天）
        save_snapshot({"openai/openai-python": 19500, "huggingface/transformers": 119800}, tmpdir)
        with patch("fetchers.star_increment.requests.get") as mock_get:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"items": MOCK_ITEMS}
            mock_get.return_value = mock_resp
            results = fetch_star_increment(
                github_token="test", top_n=20,
                ai_topics=["ai"], snapshots_dir=tmpdir
            )
    inc_map = {r["full_name"]: r["stars_increment"] for r in results}
    assert inc_map["openai/openai-python"] == 500
    assert inc_map["huggingface/transformers"] == 200
