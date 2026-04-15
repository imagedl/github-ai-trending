# tests/test_relevance_filter.py
import json
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
from summarizer.relevance_filter import (
    filter_relevant,
    _is_relevant,
    _llm_judge_relevance,
    RELEVANCE_TTL_HOURS,
)


def _make_proj(full_name, description="", summary=""):
    return {"full_name": full_name, "description": description, "summary": summary}


def test_blacklist_excludes():
    proj = _make_proj("user/pytorch-trainer", description="pytorch training framework")
    assert _is_relevant(proj) is False


def test_whitelist_includes():
    proj = _make_proj("user/cool-agent", description="an AI agent workflow tool")
    assert _is_relevant(proj) is True


def test_llm_judge_uses_cache(tmp_path):
    """命中缓存时不调用 Claude。"""
    import hashlib
    full_name = "user/borderline-repo"
    key = hashlib.md5(full_name.encode()).hexdigest()
    cache_file = tmp_path / f"{key}.json"
    cache_file.write_text(json.dumps({
        "full_name": full_name,
        "score": 1,
        "cached_at": "2099-01-01T00:00:00"  # 远未过期
    }))

    mock_client = MagicMock()
    result = _llm_judge_relevance(
        _make_proj(full_name), mock_client, relevance_dir=str(tmp_path)
    )
    assert result is True
    mock_client.messages.create.assert_not_called()


def test_llm_judge_calls_claude_on_cache_miss(tmp_path):
    """缓存未命中时调用 Claude，并写入缓存。"""
    import hashlib
    full_name = "user/borderline-repo"

    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="是", spec=["text"])]
    mock_client.messages.create.return_value = mock_response

    result = _llm_judge_relevance(
        _make_proj(full_name), mock_client, relevance_dir=str(tmp_path)
    )
    assert result is True
    mock_client.messages.create.assert_called_once()

    # 验证缓存写入
    key = hashlib.md5(full_name.encode()).hexdigest()
    cache_file = tmp_path / f"{key}.json"
    assert cache_file.exists()
    data = json.loads(cache_file.read_text())
    assert data["score"] == 1


def test_filter_relevant_without_client_falls_back_to_keyword():
    """不传 client 时，灰色项目直接排除（等同旧行为）。"""
    proj = _make_proj("user/grey-area", description="some new tech tool")
    result = filter_relevant([proj], top_n=10, client=None)
    assert result == []


def test_filter_relevant_with_client_llm_judges_grey(tmp_path):
    """传入 client 时，灰色项目由 LLM 判断。"""
    proj = _make_proj("user/grey-area", description="some new tech tool")

    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="是", spec=["text"])]
    mock_client.messages.create.return_value = mock_response

    with patch("summarizer.relevance_filter.RELEVANCE_DIR", str(tmp_path)):
        result = filter_relevant([proj], top_n=10, client=mock_client)
    assert len(result) == 1
