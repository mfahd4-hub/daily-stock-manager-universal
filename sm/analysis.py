"""Per-stock features and the technical score (0-80): Trend 25, Momentum 20, Volume 20, Patterns 15."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import patterns
from .indicators import add_indicators

BULL, BEAR = ("Spring", "False breakdown"), ("Upthrust", "False breakout")


def _f(x):
    return None if x is None or not np.isfinite(x) else float(x)


def fib(d: pd.DataFrame, look: int = 120) -> dict | None:
    w = d.iloc[-look:]
    ih, il = int(np.argmax(w.high.values)), int(np.argmin(w.low.values))
    c = float(w.close.iloc[-1])
    if il < ih:                                                       # rose, now pulling back
        lo, hi, way = float(w.low.iloc[il]), float(w.high.iloc[ih]), "up"
    else:                                                             # fell, now recovering
        lo, hi, way = float(w.low.iloc[il]), float(w.high.iloc[:il + 1].max()), "down"
    rng = hi - lo
    if rng <= 0:
        return None
    depth = (hi - c) / rng if way == "up" else (c - lo) / rng
    ret = {f"{k}%": round(hi - k / 100 * rng if way == "up" else lo + k / 100 * rng, 2) for k in (38.2, 50.0, 61.8)}
    ext = {f"{k}%": round(lo + k / 100 * rng, 2) for k in (127.2, 161.8, 200.0)}
    return dict(direction=way, swing_low=round(lo, 2), swing_high=round(hi, 2), depth=round(depth, 3),
                golden_zone=bool(way == "up" and 0.5 <= depth <= 0.618), retracements=ret, extensions=ext)


def features(df: pd.DataFrame, spy: pd.DataFrame | None) -> tuple[pd.DataFrame, dict]:
    d = add_indicators(df)
    x, c = d.iloc[-1], float(df.close.iloc[-1])
    f = {k: _f(x[k]) for k in ("close", "rsi", "macd", "macd_sig", "macd_hist", "pctb", "bw", "sma20", "sma50", "sma200",
                               "ema9", "ema21", "st", "chand_long", "atr", "rvol")}
    f["st_dir"], f["squeeze"] = int(x.st_dir), bool(x.squeeze)
    f["chg_pct"] = round((c / float(d.close.iloc[-2]) - 1) * 100, 2)
    f["atr_pct"] = _f(x.atr / c * 100)
    f["avg_dollar_vol"] = float((d.close * d.volume).iloc[-20:].mean())
    f["ret63"] = _f(c / float(d.close.iloc[-64]) - 1) if len(d) >= 64 else None
    f["rs63"] = None
    if f["ret63"] is not None and spy is not None:
        f["rs63"] = f["ret63"] - (float(spy.close.asof(d.index[-1])) / float(spy.close.asof(d.index[-64])) - 1)
    f["high52"] = float(d.high.iloc[-252:].max())
    f["dist_52w_pct"] = round((c / f["high52"] - 1) * 100, 1)
    f["ad_pct"] = float(d.mfv.iloc[-20:].sum() / max(d.volume.iloc[-20:].sum(), 1.0))
    f["ad_divergence"] = bool(c < float(d.close.iloc[-21]) and d.ad.iloc[-1] > d.ad.iloc[-21])
    f["hist_up"] = bool(d.macd_hist.iloc[-1] > d.macd_hist.iloc[-2])
    f["macd_cross"] = bool(d.macd_hist.iloc[-1] > 0 and (d.macd_hist.iloc[-4:-1] <= 0).any())
    f["st_flip"] = bool(x.st_dir == 1 and (d.st_dir.iloc[-6:-1] == -1).any())
    up5 = d.iloc[-5:][d.close.diff().iloc[-5:] > 0]
    f["up_rvol"] = _f(up5.rvol.max()) if len(up5) else 0.0
    res20 = d.high.rolling(20).max().shift()
    bo = (d.close > res20) & (d.rvol >= 1.3)
    f["breakout_today"] = bool(bo.iloc[-1])
    f["breakout_recent"] = bool(any(bo.iloc[-i] and c > res20.iloc[-i] for i in range(2, 6)))
    f["fib"] = fib(d)
    f["patterns"] = patterns.detect(d)
    f["ext20"] = (c - f["sma20"]) / f["atr"] if f["sma20"] and f["atr"] else 0.0
    f["bar_date"] = d.index[-1].strftime("%Y-%m-%d")
    return d, f


def technical(f: dict) -> tuple[dict, list[dict]]:
    c, why = f["close"], []

    def add(cat, pts, text):
        if pts:
            why.append(dict(cat=cat, pts=pts, text=text))
        return pts

    above = lambda k: f[k] is not None and c > f[k]                                          # noqa: E731
    t = add("Trend", 5 * above("sma50"), "close above the 50-day average")
    t += add("Trend", 5 * above("sma200"), "close above the 200-day average")
    t += add("Trend", 4 * bool(f["sma50"] and f["sma200"] and f["sma50"] > f["sma200"]), "50-day average above the 200-day")
    t += add("Trend", 2 * above("sma20"), "close above the 20-day average")
    t += add("Trend", 3 * (f["ema9"] > f["ema21"]), "EMA 9 above EMA 21")
    t += add("Trend", 4 * (f["st_dir"] == 1), "Supertrend bullish")
    t += add("Trend", 2 * above("chand_long"), "above the Chandelier Exit")

    r = f["rsi"] or 50.0
    m = add("Momentum", 6 if 55 <= r <= 70 else 4 if 50 <= r < 55 or 70 < r <= 78 else 2 if 45 <= r < 50 else 0, f"RSI {r:.0f}")
    m += add("Momentum", 4 * ((f["macd_hist"] or 0) > 0), "MACD above its signal line")
    m += add("Momentum", 2 * f["hist_up"], "MACD histogram rising")
    m += add("Momentum", 2 * ((f["macd"] or 0) > 0), "MACD above zero")
    rs = f["rs63"]
    if rs is not None:
        m += add("Momentum", 6 if rs > 0.10 else 4 if rs > 0.03 else 2 if rs > 0 else 0, f"3-month return {rs * 100:+.0f} points against SPY")

    rv = f["rvol"] or 0.0
    if f["chg_pct"] > 0:
        v = add("Volume", 6 if rv >= 2 else 5 if rv >= 1.5 else 3 if rv >= 1.2 else 0, f"up day on {rv:.1f}x volume")
    else:
        v = add("Volume", -4 if f["chg_pct"] < 0 and rv >= 1.5 else 0, f"down day on {rv:.1f}x volume")
    a = f["ad_pct"]
    v += add("Volume", 6 if a > 0.10 else 3 if a > 0.03 else -4 if a < -0.10 else 0, f"20-day accumulation/distribution {a:+.2f}")
    v += add("Volume", 2 * f["ad_divergence"], "accumulation while the price fell")
    v += add("Volume", 6 if f["breakout_today"] else 4 if f["breakout_recent"] else 0, "20-day breakout on volume")

    kinds = {p["type"] for p in f["patterns"]}
    p = add("Patterns", 6 * bool(kinds & set(BULL)), "spring or false breakdown")
    p += add("Patterns", 4 * bool(f["fib"] and f["fib"]["golden_zone"] and f["chg_pct"] > 0), "turning up from the 50-61.8% retracement")
    p += add("Patterns", 3 * f["squeeze"], "Bollinger squeeze")
    p += add("Patterns", 2 * (f["dist_52w_pct"] >= -5), "within 5% of the 52-week high")
    p += add("Patterns", -8 * bool(kinds & set(BEAR)), "upthrust or false breakout")
    p += add("Patterns", -4 * (f["ext20"] > 3), f"stretched {f['ext20']:.1f} ATR above the 20-day average")
    return dict(trend=int(t), momentum=int(m), volume=int(v), patterns=int(p)), why
