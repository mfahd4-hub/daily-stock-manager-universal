from __future__ import annotations

import numpy as np
import pandas as pd


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def _supertrend(h, l, c, atr, mult: float = 3.0):
    up, lo = (h + l) / 2 + mult * atr, (h + l) / 2 - mult * atr
    line, d = np.full(len(c), np.nan), np.zeros(len(c), int)
    fu = fl = np.nan
    for i in range(len(c)):
        if np.isnan(atr[i]):
            continue
        fu = up[i] if np.isnan(fu) or up[i] < fu or c[i - 1] > fu else fu
        fl = lo[i] if np.isnan(fl) or lo[i] > fl or c[i - 1] < fl else fl
        prev = d[i - 1] if i else 0
        d[i] = (-1 if c[i] < fl else 1) if prev == 1 else (1 if c[i] > fu else -1) if prev == -1 else (1 if c[i] >= (h[i] + l[i]) / 2 else -1)
        line[i] = fl if d[i] == 1 else fu
    return line, d


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    c, h, l, v = d.close, d.high, d.low, d.volume
    for n in (20, 50, 200):
        d[f"sma{n}"] = c.rolling(n).mean()
    d["ema9"], d["ema21"] = c.ewm(span=9, adjust=False).mean(), c.ewm(span=21, adjust=False).mean()
    x = c.diff()
    d["rsi"] = 100 - 100 / (1 + _wilder(x.clip(lower=0), 14) / _wilder(-x.clip(upper=0), 14).replace(0, np.nan))
    d["macd"] = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    d["macd_sig"] = d.macd.ewm(span=9, adjust=False).mean()
    d["macd_hist"] = d.macd - d.macd_sig
    sd = c.rolling(20).std(ddof=0)
    d["bb_up"], d["bb_lo"] = d.sma20 + 2 * sd, d.sma20 - 2 * sd
    d["pctb"], d["bw"] = (c - d.bb_lo) / (4 * sd).replace(0, np.nan), 4 * sd / d.sma20
    d["squeeze"] = d.bw <= d.bw.rolling(120, min_periods=60).quantile(0.2)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    d["atr"] = _wilder(tr, 14)
    d["st"], d["st_dir"] = _supertrend(h.values, l.values, c.values, _wilder(tr, 10).values)
    d["chand_long"] = h.rolling(22).max() - 3 * _wilder(tr, 22)
    d["vol_avg20"] = v.rolling(20).mean()
    d["rvol"] = v / d.vol_avg20.shift().replace(0, np.nan)
    clv = ((c - l) - (h - c)) / (h - l).replace(0, np.nan)
    d["mfv"] = clv.fillna(0) * v
    d["ad"] = d.mfv.cumsum()
    return d
