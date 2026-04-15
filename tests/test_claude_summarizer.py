import pytest
import json
import base64
import tempfile
from unittest.mock import patch, MagicMock
from summarizer.claude_summarizer import summarize_projects, _get_readme

PROJECTS = [
    {
        "full_name": "huggingface/transformers",
        "description": "State-of-the-art ML",
        "url": "https://github.com/huggingface/transformers",
        "total_stars": 120000,
        "language": "Python",
        "topics": ["nlp", "machine-learning"],
    }
]

def test_get_readme_returns_string():
    with patch("summarizer.claude_summarizer.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "content": base64.b64encode(b"# Hello World\nThis is a test readme.").decode()
        }
        mock_get.return_value = mock_resp
        result = _get_readme("huggingface/transformers", "test_token", max_chars=2000)
    assert isinstance(result, str)
    assert "Hello World" in result

def test_get_readme_returns_empty_on_404():
    with patch("summarizer.claude_summarizer.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_get.return_value = mock_resp
        result = _get_readme("some/private-repo", "test_token", max_chars=2000)
    assert result == ""

def test_summarize_projects_returns_summaries():
    mock_client = MagicMock()
    mock_message = MagicMock()
    mock_message.content = [MagicMock(text="这是一个自然语言处理库，优势是支持多种模型，适用于文本分析场景。")]
    mock_client.messages.create = MagicMock(return_value=mock_message)

    with tempfile.TemporaryDirectory() as tmpdir:
        with patch("summarizer.claude_summarizer.anthropic.Anthropic", return_value=mock_client):
            with patch("summarizer.claude_summarizer._get_readme", return_value="readme text"):
                results = summarize_projects(
                    projects=PROJECTS,
                    api_key="test_key",
                    model="claude-haiku-4-5",
                    github_token="test_token",
                    max_concurrent=1,
                    cache_ttl_hours=24,
                    summaries_dir=tmpdir,
                    readme_excerpt_chars=2000,
                )
    assert len(results) == 1
    assert "summary" in results[0]
    assert "自然语言处理" in results[0]["summary"]

def test_summarize_projects_uses_cache():
    """相同项目第二次调用时不再调用 Claude API。"""
    mock_client = MagicMock()
    mock_message = MagicMock()
    mock_message.content = [MagicMock(text="缓存摘要内容")]
    mock_client.messages.create = MagicMock(return_value=mock_message)

    with tempfile.TemporaryDirectory() as tmpdir:
        with patch("summarizer.claude_summarizer.anthropic.Anthropic", return_value=mock_client):
            with patch("summarizer.claude_summarizer._get_readme", return_value="readme"):
                # 第一次调用
                summarize_projects(
                    projects=PROJECTS, api_key="k", model="claude-haiku-4-5",
                    github_token="t", max_concurrent=1, cache_ttl_hours=24,
                    summaries_dir=tmpdir, readme_excerpt_chars=2000,
                )
                first_call_count = mock_client.messages.create.call_count
                # 第二次调用（应命中缓存）
                summarize_projects(
                    projects=PROJECTS, api_key="k", model="claude-haiku-4-5",
                    github_token="t", max_concurrent=1, cache_ttl_hours=24,
                    summaries_dir=tmpdir, readme_excerpt_chars=2000,
                )
                second_call_count = mock_client.messages.create.call_count
    assert first_call_count == 1
    assert second_call_count == 1, "Cache should prevent second API call"
