"""Wyckoff-style traps in the last five sessions. Support and resistance are the extremes of the 20 sessions before the break."""
from __future__ import annotations

import pandas as pd


def detect(d: pd.DataFrame, last: int = 5) -> list[dict]:
    out, n = [], len(d)
    for i in range(max(n - last, 25), n):
        b, prev = d.iloc[i], d.iloc[i - 1]
        ref = d.iloc[i - 21:i - 1]                      # ends before the bar that may have closed beyond the level
        sup, res, atr = float(ref.low.min()), float(ref.high.max()), float(b.atr)
        ago, day = n - 1 - i, d.index[i].strftime("%Y-%m-%d")
        base = dict(date=day, bars_ago=ago)
        if b.close > sup and b.close > b.open:
            if prev.close < sup:
                out.append(base | dict(type="False breakdown", bias="bullish", level=round(sup, 2), low=float(min(b.low, prev.low)),
                                       detail=f"closed below {sup:.2f}, then back above it"))
            elif b.low < sup - 0.05 * atr and prev.close >= sup:
                out.append(base | dict(type="Spring", bias="bullish", level=round(sup, 2), low=float(b.low),
                                       detail=f"dipped below {sup:.2f} and closed above it the same day"))
        if b.close < res and b.close < b.open:
            if prev.close > res:
                out.append(base | dict(type="False breakout", bias="bearish", level=round(res, 2),
                                       detail=f"closed above {res:.2f}, then back below it"))
            elif b.high > res + 0.05 * atr and prev.close <= res:
                out.append(base | dict(type="Upthrust", bias="bearish", level=round(res, 2),
                                       detail=f"pushed above {res:.2f} and closed below it the same day"))
    return out
