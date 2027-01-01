"""Corrupt news inputs fail closed: unknown market / non-string headline or
keywords must abstain (no news, neutral sentiment), never crash the scan
or match a bare-string keyword per character."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import news
from core.news_classifier import archive_headlines, news_score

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

def test_news_score_bare_string_not_per_character():
    # one headline, not 12 single-character headlines scoring neutral
    assert news_score("Profit jumps") == news_score(["Profit jumps"])
    assert news_score("Profit jumps")["event_count"] == 1
    # corrupt containers abstain neutral, never crash
    for bad in (123, {"h": "fraud"}, None):
        s = news_score(bad)
        assert s["score"] == 50 and s["event_count"] == 0, bad

def test_archive_headlines_market_allowlist():
    data = os.path.realpath(os.path.join(os.path.dirname(__file__),
                                         "..", "data"))
    before = set(os.listdir(data)) if os.path.isdir(data) else set()
    for bad_market in ("../evil", "../../tmp/evil", "IN/../../evil",
                       "XX", "", None, 123, ["IN"]):
        archive_headlines(bad_market, ["Profit jumps"], "2027-01-01")
    after = set(os.listdir(data)) if os.path.isdir(data) else set()
    assert after == before  # traversal/unknown market wrote nothing
    assert not os.path.exists(os.path.join(data, "..", "evil.jsonl"))

def test_archive_headlines_corrupt_inputs_write_nothing():
    path = os.path.realpath(os.path.join(os.path.dirname(__file__), "..",
                                         "data", "news_archive_IN.jsonl"))
    size = os.path.getsize(path) if os.path.exists(path) else None
    archive_headlines("IN", ["Profit jumps"], "not-a-date")
    archive_headlines("IN", ["Profit jumps"], None)
    archive_headlines("IN", 123, "2027-01-01")
    archive_headlines("IN", [123, None, ""], "2027-01-01")
    assert (os.path.getsize(path) if os.path.exists(path) else None) == size

if __name__ == "__main__":
    test_matches_keyword_corrupt(); test_unknown_market_no_news(); test_corrupt_cache_refetch_empty()
    test_news_score_bare_string_not_per_character()
    test_archive_headlines_market_allowlist()
    test_archive_headlines_corrupt_inputs_write_nothing()
    print("ok")
