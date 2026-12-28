"""News classifier tests — word-boundary regression, no network.
Run: .venv/bin/python tests/test_news_classifier.py"""
import sys
sys.path.insert(0, ".")
from core.news_classifier import classify, news_score

def events(h):
    return {e["event"] for e in classify(h)["events"]}

# word-boundary: substrings must not trigger events
assert events("Company files quarterly report") == set()
assert events("Finance ministry reviews missile programme") == set()
assert events("Promoter pledges shares, no default risk") == set()
assert events("Firm denies fraud, rules out bankruptcy") == set()
assert events("No dividend, but record profit") == {"earnings_beat"}
assert "default_risk" in events("No relief as firm faces default")  # negator too far

# real hits still classify, with polarity
assert "fraud_probe" in events("SEBI probe into fraud at firm")
assert classify("SEBI probe into fraud at firm")["polarity"] == "negative"
assert "takeover" in events("Acquirer launches open offer for majority stake")
assert "earnings_beat" in events("Net profit rises, strong results")
assert "earnings_miss" in events("Firm posts net loss, weak results")

# score stays damped 25-75 even on extreme input
s = news_score(["fraud probe scam default bankruptcy"] * 20)
assert 25 <= s["score"] <= 75, s
s = news_score(["record profit, buyback and dividend"] * 20)
assert 25 <= s["score"] <= 75, s
assert news_score([])["score"] == 50

print("test_news_classifier: all pass")
