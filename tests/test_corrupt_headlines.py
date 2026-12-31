"""Corrupt headlines must not crash the news classifier/score.
Run: .venv/bin/python tests/test_corrupt_headlines.py"""
import math, sys
sys.path.insert(0, ".")
from core.news_classifier import classify, news_score

# valid behaviour unchanged
assert classify("Profit jumps at firm")["polarity"] == "positive"
assert classify("SEBI probe into fraud")["polarity"] == "negative"
assert news_score(["Profit jumps"])["score"] == 52.5
assert news_score([])["score"] == 50

# corrupt headline -> neutral, no crash
for bad in (None, 123, math.nan, math.inf, ["fraud"], {"h": "fraud"}, "", "  "):
    c = classify(bad)
    assert c["impact"] == 0 and c["events"] == [] and c["polarity"] == "neutral", bad

# one corrupt headline must not kill the rest of the batch
s = news_score(["Profit jumps", None, 42])
assert s["score"] == 52.5 and s["event_count"] == 1, s
# missing headline list -> neutral score, no crash
assert news_score(None)["score"] == 50
assert news_score(None)["event_count"] == 0

print("test_corrupt_headlines: all pass")
