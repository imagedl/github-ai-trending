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
