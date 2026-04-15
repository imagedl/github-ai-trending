import pytest
from unittest.mock import patch, MagicMock
from fetchers.trending import fetch_trending

MOCK_HTML = """
<html><body>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/openai/openai-python">openai / <strong>openai-python</strong></a>
  </h2>
  <p class="col-9 color-fg-muted my-1 pr-4">The official Python library for the OpenAI API ai llm</p>
  <span class="d-inline-block float-sm-right">
    <a class="Link--muted d-inline-block mr-3" href="/openai/openai-python/stargazers">
      <svg></svg> 12,345
    </a>
  </span>
  <span class="d-inline-block float-sm-right">
    <span itemprop="programmingLanguage">Python</span>
  </span>
  <span class="float-sm-right">
    <svg></svg>
    1,234 stars today
  </span>
</article>
</body></html>
"""

def test_fetch_trending_returns_list():
    with patch("fetchers.trending.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = MOCK_HTML
        mock_get.return_value = mock_resp
        results = fetch_trending(since="daily", github_token="test_token")
    assert isinstance(results, list)

def test_fetch_trending_item_fields():
    with patch("fetchers.trending.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = MOCK_HTML
        mock_get.return_value = mock_resp
        results = fetch_trending(since="daily", github_token="test_token")
    assert len(results) > 0, "Expected at least one AI-related result"
    item = results[0]
    assert "full_name" in item
    assert "description" in item
    assert "url" in item
    assert "stars_increment" in item
    assert "total_stars" in item
    assert "language" in item

def test_fetch_trending_filters_non_ai():
    non_ai_html = """
    <html><body>
    <article class="Box-row">
      <h2 class="h3 lh-condensed">
        <a href="/torvalds/linux">torvalds / <strong>linux</strong></a>
      </h2>
      <p class="col-9 color-fg-muted my-1 pr-4">Linux kernel source tree</p>
    </article>
    </body></html>
    """
    with patch("fetchers.trending.requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = non_ai_html
        mock_get.return_value = mock_resp
        results = fetch_trending(since="daily", github_token="test_token")
    assert results == []

def test_fetch_trending_returns_empty_on_error():
    with patch("fetchers.trending.requests.get") as mock_get:
        import requests as req
        mock_get.side_effect = req.RequestException("connection error")
        results = fetch_trending(since="daily", github_token="test_token")
    assert results == []

def test_parse_star_count_handles_k_unit():
    from fetchers.trending import _parse_star_count
    assert _parse_star_count("12.3k stars today") == 12300
    assert _parse_star_count("1,234 stars today") == 1234
    assert _parse_star_count("2k stars this week") == 2000
    assert _parse_star_count("no numbers") == 0
