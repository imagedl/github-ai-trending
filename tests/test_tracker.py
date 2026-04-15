# tests/test_tracker.py
import json
import pytest
from pathlib import Path
from storage.tracker import load_seen, save_seen, enrich_with_seen

def test_load_seen_returns_empty_when_file_missing(tmp_path):
    result = load_seen(tmp_path / "seen.json")
    assert result == {}

def test_save_and_reload(tmp_path):
    path = tmp_path / "seen.json"
    data = {"owner/repo": {"count": 2, "first_seen": "2026-01-01", "last_seen": "2026-04-15"}}
    save_seen(data, path)
    assert load_seen(path) == data

def test_enrich_new_project(tmp_path):
    seen = {}
    projects = [{"full_name": "owner/repo", "description": "test"}]
    enriched = enrich_with_seen(projects, seen, date_str="2026/04/15")
    assert enriched[0]["seen_count"] == 1
    assert seen["owner/repo"]["count"] == 1
    assert seen["owner/repo"]["first_seen"] == "2026/04/15"

def test_enrich_existing_project(tmp_path):
    seen = {"owner/repo": {"count": 2, "first_seen": "2026/04/01", "last_seen": "2026/04/14"}}
    projects = [{"full_name": "owner/repo", "description": "test"}]
    enriched = enrich_with_seen(projects, seen, date_str="2026/04/15")
    assert enriched[0]["seen_count"] == 3
    assert seen["owner/repo"]["count"] == 3

def test_enrich_trending_label(tmp_path):
    seen = {"owner/repo": {"count": 2, "first_seen": "2026/04/13", "last_seen": "2026/04/14",
                           "consecutive_days": 2}}
    projects = [{"full_name": "owner/repo", "description": "test"}]
    enriched = enrich_with_seen(projects, seen, date_str="2026/04/15")
    assert enriched[0]["trending_label"] == "🚀 持续上升"

def test_enrich_same_day_does_not_increment(tmp_path):
    """同一天多次调用不应递增 count。"""
    seen = {"owner/repo": {"count": 2, "first_seen": "2026/04/01", "last_seen": "2026/04/15",
                           "consecutive_days": 2}}
    projects = [{"full_name": "owner/repo", "description": "test"}]
    enriched = enrich_with_seen(projects, seen, date_str="2026/04/15")
    assert enriched[0]["seen_count"] == 2  # 不应变成 3
    assert seen["owner/repo"]["count"] == 2  # seen 也不应变

def test_enrich_non_consecutive_days_resets_label(tmp_path):
    """跳过 1 天以上时 consecutive_days 重置为 1，不触发持续上升标签。"""
    seen = {"owner/repo": {"count": 5, "first_seen": "2026/04/01", "last_seen": "2026/04/10",
                           "consecutive_days": 5}}
    projects = [{"full_name": "owner/repo", "description": "test"}]
    enriched = enrich_with_seen(projects, seen, date_str="2026/04/15")
    assert enriched[0]["trending_label"] == ""
    assert seen["owner/repo"]["consecutive_days"] == 1
