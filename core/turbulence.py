"""Market stress gates (FinRL turbulence + Freqtrade dissimilarity index).

Turbulence: Mahalanobis distance of today's cross-sectional returns from
their historical mean/covariance — spikes when assets move abnormally
together. DI: distance of today's feature vector from the training
distribution; high DI = regime the rules were never validated in.
Both are gates (reduce/block new entries), never trade triggers.
Pure numpy, deterministic."""
import math
import numpy as np

def _as_float_array(values):
    try:
        raw = np.asarray(values)
    except (TypeError, ValueError):
        return None
    if raw.dtype.kind not in "iuf":
        # Bool/string/object entries are corrupt, not numbers: float()
        # parsing read True as a 1.0 return (turbulence 0.0, gate open)
        # and "200" closes as a bull regime. NaN poisons every gate
        # closed via the isfinite checks instead.
        return np.full(raw.shape, np.nan) if raw.shape else None
    return raw.astype(float)

def turbulence_index(returns: np.ndarray, lookback=252) -> float:
    """returns: (days x assets). Uses all but last row as history."""
    returns = _as_float_array(returns)
    if returns is None or returns.ndim != 2 or len(returns) < 60 \
            or returns.shape[1] < 3:
        return 0.0
    # Corrupt lookback crashed, or (0/True/negative) sliced an empty or
    # wrong history giving NaN turbulence, which compares False vs any
    # threshold and fails the gate OPEN. Corrupt window = max stress.
    if isinstance(lookback, bool) or not isinstance(lookback, int) \
            or lookback < 30:
        return float("inf")
    if not np.isfinite(returns).all():
        return float("inf")  # corrupt returns = maximal stress, never NaN
    hist, today = returns[-lookback-1:-1], returns[-1]
    mu = hist.mean(axis=0)
    cov = np.cov(hist, rowvar=False)
    cov += np.eye(cov.shape[0]) * 1e-6  # ridge for stability
    try:
        inv = np.linalg.inv(cov)
    except np.linalg.LinAlgError:
        inv = np.linalg.pinv(cov)
    d = today - mu
    return round(float(d @ inv @ d), 2)

def turbulence_gate(returns: np.ndarray, threshold=None) -> dict:
    """Threshold defaults to 99th percentile of historical turbulence
    (FinRL-style); above it, new entries are blocked."""
    returns = _as_float_array(returns)
    if returns is None:
        return {"turbulence": None, "threshold": None, "blocked": True,
                "note": "corrupt returns: gate fails closed"}
    if returns.ndim != 2 or len(returns) < 120:
        return {"turbulence": 0.0, "threshold": None, "blocked": False,
                "note": "insufficient history"}
    if not np.isfinite(returns).all():
        # Corrupt feed: NaN turbulence compares False vs threshold, which
        # would fail OPEN exactly when data cannot be trusted.
        return {"turbulence": None, "threshold": None, "blocked": True,
                "note": "corrupt returns: gate fails closed"}
    if threshold is not None:
        # A NaN/inf threshold compares False against any turbulence,
        # failing OPEN; a negative one is not a real stress bound.
        if isinstance(threshold, (bool, str)):
            # bool/string is not a real stress bound ("100000" parsed
            # by float() set a threshold nothing could ever breach)
            threshold = float("nan")
        try:
            threshold = float(threshold)
        except (TypeError, ValueError):
            threshold = float("nan")
        if not math.isfinite(threshold) or threshold < 0:
            return {"turbulence": None, "threshold": None, "blocked": True,
                    "note": "corrupt threshold: gate fails closed"}
    hist_turb = [turbulence_index(returns[:i+1])
                 for i in range(80, len(returns) - 1, 5)]
    thr = threshold if threshold is not None else \
        float(np.percentile(hist_turb, 99))
    now = turbulence_index(returns)
    return {"turbulence": now, "threshold": round(thr, 2),
            "blocked": now > thr,
            "note": "stress regime: no new paper entries" if now > thr
                    else "normal"}

def dissimilarity_index(features_today, features_history) -> float:
    """Mean |z| of today's features vs history; >3 = out-of-distribution."""
    hist = _as_float_array(features_history)
    today = _as_float_array(features_today)
    if hist is None or today is None:
        return float("inf")
    if hist.ndim != 2 or len(hist) < 30:
        return 0.0
    if hist.shape[1] == 0:
        return float("inf")  # zero features: mean of empty = NaN, not OOD-safe
    if today.ndim != 1 or today.shape[0] != hist.shape[1]:
        return float("inf")  # mismatched feature vector = OOD, not a crash
    if not (np.isfinite(hist).all() and np.isfinite(today).all()):
        return float("inf")  # corrupt features = out-of-distribution
    mu, sd = hist.mean(axis=0), hist.std(axis=0)
    sd[sd == 0] = 1.0
    return round(float(np.mean(np.abs((today - mu) / sd))), 3)

def regime_gate(index_closes) -> dict:
    """Index trend regime, backtest parity: risk_on iff index close is
    above its EMA50 (core/backtest.py regime_filter). Bull/bear labels
    also use EMA200. Insufficient/corrupt data fails closed."""
    closes = _as_float_array(index_closes)
    # EMA uses every close, so a corrupt/non-positive bar anywhere in
    # the series poisons it (negative history once gave risk_on=True).
    if closes is None or closes.ndim != 1 or len(closes) < 60 \
            or not np.isfinite(closes).all() or (closes <= 0).any():
        return {"regime": "unknown", "risk_on": False,
                "note": "insufficient/corrupt closes: gate fails closed"}
    def _ema(values, span):
        alpha = 2.0 / (span + 1)
        out = values[0]
        for v in values[1:]:
            out = alpha * v + (1 - alpha) * out
        return out
    ema50 = _ema(closes, 50)
    ema200 = _ema(closes, 200) if len(closes) >= 200 else ema50
    price = closes[-1]
    regime = "bull" if price > ema50 > ema200 else "bear" if price < ema50 < ema200 else "sideways"
    return {"regime": regime, "risk_on": bool(price > ema50),
            "price_vs_ema50_pct": round(float(price/ema50-1)*100, 2)}
