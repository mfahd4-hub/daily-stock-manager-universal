"""Entry, stop, targets, signal and position size, by the rules written in README.md."""
from __future__ import annotations

import pandas as pd

from .analysis import BEAR, BULL
from .config import Config


def resistance(d: pd.DataFrame, f: dict, entry: float) -> list[tuple[float, str]]:
    """Real overhead levels: clustered swing highs, the 52-week high, Fibonacci extensions; at least half an ATR apart."""
    atr, w = f["atr"], d.iloc[-252:]
    h = w.high.values
    swings = sorted(float(h[i]) for i in range(5, len(h) - 5) if h[i] == h[i - 5:i + 6].max())
    groups: list[list[float]] = []
    for x in swings:
        if groups and x - groups[-1][-1] <= max(0.5 * atr, 0.01 * x):
            groups[-1].append(x)
        else:
            groups.append([x])
    lv = [(sum(g) / len(g), f"swing high{'s x' + str(len(g)) if len(g) > 1 else ''}") for g in groups]
    lv.append((f["high52"], "52-week high"))
    if f["fib"]:
        lv += [(v, f"Fibonacci {k}") for k, v in f["fib"]["extensions"].items()]
    out: list[tuple[float, str]] = []
    for x, why in sorted(lv):
        if x > entry + 0.3 * atr and (not out or x - out[-1][0] >= 0.5 * atr):
            out.append((x, why))
    return out


def build_plan(d: pd.DataFrame, f: dict, trigger: bool = False) -> dict:
    atr, c = f["atr"], f["close"]
    entry = float(d.high.iloc[-10:].max()) + 0.05 * atr if trigger else c
    cand = [float(d.low.iloc[-10:].min()) - 0.1 * atr, entry - 2 * atr, f["chand_long"] or 0.0]
    ok = [x for x in cand if 1.0 <= (entry - x) / atr <= 3.5]
    stop = max(ok) if ok else entry - 2 * atr
    trap = next((p for p in reversed(f["patterns"]) if p["type"] in BULL), None)
    if trap and not trigger and 0.5 <= (entry - trap["low"]) / atr + 0.2 <= 3.5:
        stop = trap["low"] - 0.2 * atr
    risk = entry - stop
    t = resistance(d, f, entry)[:3]
    for m in (1.5, 3.0, 4.5):                                        # R multiples only where no real level is left
        if len(t) < 3 and entry + m * risk > (t[-1][0] + 0.5 * atr if t else entry):
            t.append((entry + m * risk, f"{m:g}R"))
    while len(t) < 3:
        t.append((t[-1][0] + 1.5 * risk, "+1.5R"))
    rr = [(x - entry) / risk for x, _ in t]
    return dict(entry=round(entry, 2), stop=round(stop, 2), stop_pct=round(risk / entry * 100, 2),
                t1=round(t[0][0], 2), t2=round(t[1][0], 2), t3=round(t[2][0], 2),
                rr_t1=round(rr[0], 2), rr_t2=round(rr[1], 2), rr_t3=round(rr[2], 2), target_basis=[w for _, w in t],
                entry_type="Buy-stop above the 10-day high" if trigger else "Buy near the last close",
                trail="after T1 trail the stop with the Chandelier Exit")


def early_setups(f: dict) -> list[str]:
    s = [p["type"].lower() for p in f["patterns"] if p["type"] in BULL]
    if f["st_flip"]:
        s.append("fresh Supertrend flip")
    if f["fib"] and f["fib"]["golden_zone"]:
        s.append("50-61.8% Fibonacci pullback")
    if f["squeeze"] and f["ad_pct"] > 0.05:
        s.append("squeeze with accumulation")
    if f["macd_cross"]:
        s.append("fresh MACD cross")
    return s


def classify(f: dict, score: float, plan: dict, regime: dict, days_to_earnings: int | None, cfg: Config) -> tuple[str, list[str], list[str]]:
    """Returns signal, why, and what is missing for Confirmed Buy."""
    c, need = f["close"], cfg.confirm_min_score + (cfg.risk_off_score_penalty if regime["label"] == "Risk-off" else 0)
    trap = [p["type"] for p in f["patterns"] if p["type"] in BEAR]
    rr = plan["rr_t1"] >= cfg.min_rr_t1 and plan["rr_t2"] >= cfg.min_rr_t2
    vol = f["breakout_today"] or f["breakout_recent"] or ((f["up_rvol"] or 0) >= 1.3 and f["ad_pct"] > 0)
    tests = [(score >= need, f"score {score:.0f}, needs {need:.0f}"),
             (bool(f["sma50"] and f["sma200"] and c > f["sma50"] and c > f["sma200"]), "close above the 50 and 200-day averages"),
             (f["st_dir"] == 1, "bullish Supertrend"), ((f["macd_hist"] or 0) > 0, "MACD above its signal line"),
             (45 <= (f["rsi"] or 0) <= 78, f"RSI between 45 and 78 (now {f['rsi'] or 0:.0f})"), (bool(vol), "volume confirmation"),
             (bool(f["chand_long"] and c > f["chand_long"]), "close above the Chandelier Exit"),
             (not trap, "no upthrust or false breakout"),
             (rr, f"reward/risk of {cfg.min_rr_t1:g} to T1 and {cfg.min_rr_t2:g} to T2 (now {plan['rr_t1']:.1f} and {plan['rr_t2']:.1f})")]
    missing = [t for ok, t in tests if not ok]
    setups = early_setups(f)
    sig = "None"
    if not missing:
        sig, why = "Confirmed Buy", ["all nine confirmation rules met"] + setups
    elif score >= cfg.early_min_score and setups and f["hist_up"] and rr and not trap:
        sig, why = "Early Entry", setups
    elif score >= cfg.watch_min_score:
        sig, why = "Watch", []
    else:
        why = []
    if days_to_earnings is not None and 0 <= days_to_earnings <= 2 and sig in ("Confirmed Buy", "Early Entry"):
        sig, missing = "Watch", missing + [f"earnings in {days_to_earnings} day(s)"]
    return sig, why, missing


def position_size(plan: dict, account: float, risk_pct: float) -> dict:
    risk = plan["entry"] - plan["stop"]
    want = account * risk_pct / 100 / risk if risk > 0 else 0
    shares = int(min(want, 0.25 * account / plan["entry"]))
    return dict(shares=shares, position_value=shares * plan["entry"], actual_risk=shares * risk, capped=want > 0.25 * account / plan["entry"])
