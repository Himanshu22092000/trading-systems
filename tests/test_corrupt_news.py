"""Corrupt news inputs fail closed: unknown market / non-string headline or
keywords must abstain (no news, neutral sentiment), never crash the scan
or match a bare-string keyword per character."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import news

def test_matches_keyword_corrupt():
    assert news.matches_keyword(None, ["Apple"]) is False
    assert news.matches_keyword(123, ["Apple"]) is False
    assert news.matches_keyword("Apple rises", [123, None]) is False
    assert news.matches_keyword("Apple rises", 123) is False
    assert news.matches_keyword("A rises", "Apple") is False  # not per-char
    assert news.matches_keyword("Apple rises", "Apple") is True
    assert news.matches_keyword("Apple rises", ["Apple"]) is True

def test_unknown_market_no_news():
    assert news.headlines("XX") == []
    assert news.headlines("../etc") == []
    assert news.headlines(None) == []
    assert news.sentiment_score("XX") == 50.0

def test_corrupt_cache_refetch_empty(tmp_path=None):
    import tempfile
    orig_cache, orig_feeds = news.CACHE, news.FEEDS
    try:
        with tempfile.TemporaryDirectory() as d:
            news.CACHE = d
            news.FEEDS = {"IN": []}
            with open(os.path.join(d, "news_IN.json"), "w") as f:
                f.write("{not json")
            assert news.headlines("IN") == []
            with open(os.path.join(d, "news_IN.json"), "w") as f:
                json.dump(["Good headline", 123, None], f)
            assert news.headlines("IN") == ["Good headline"]
    finally:
        news.CACHE, news.FEEDS = orig_cache, orig_feeds

if __name__ == "__main__":
    test_matches_keyword_corrupt(); test_unknown_market_no_news(); test_corrupt_cache_refetch_empty()
    print("ok")
