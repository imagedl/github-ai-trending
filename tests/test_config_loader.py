import pytest
import os
import tempfile
import yaml
from config_loader import load_config

def test_load_config_returns_dict():
    cfg = {
        "github": {"token": "test_token", "ai_topics": ["ai"]},
        "claude": {"api_key": "test_key", "model": "claude-haiku-4-5",
                   "max_concurrent": 5, "summary_cache_ttl_hours": 24},
        "feishu": {"webhook_url": "https://example.com/hook"},
        "report": {"top_n": 20, "readme_excerpt_chars": 2000},
        "schedule": {"daily_cron": "0 9 * * *", "weekly_cron": "0 9 * * 1"},
    }
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
        yaml.dump(cfg, f)
        tmp_path = f.name
    try:
        result = load_config(tmp_path)
        assert result["github"]["token"] == "test_token"
        assert result["claude"]["model"] == "claude-haiku-4-5"
        assert result["report"]["top_n"] == 20
    finally:
        os.unlink(tmp_path)

def test_load_config_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_config("/nonexistent/path/config.yaml")
