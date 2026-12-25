"""US universe: mega-cap + sector leaders. CORE = original 20 (digest
default). UNIVERSE = expanded 50."""
CORE = ["MSFT","AAPL","NVDA","AMZN","GOOGL","META","AVGO","BRK-B","JPM","V",
 "UNH","XOM","MA","PG","HD","COST","MRK","PEP","KO","WMT"]

UNIVERSE = CORE + [
 "TSLA","AMD","NFLX","CRM","ORCL","ADBE","CSCO","ACN","LIN","ABT",
 "TMO","DHR","LLY","PFE","BAC","GS","MS","CAT","GE","HON",
 "UNP","LOW","SBUX","NKE","DIS","CVX","AMGN","INTU","QCOM","TXN",
]
INDEX = "^GSPC"  # S&P 500
WATCHLIST_ALERTS = {"NVDA": 125, "AVGO": 350, "GOOGL": 255}  # dip alerts only
