from __future__ import annotations

import time

import pandas as pd

from . import analysis, catalysts, data, signals, storage, universe
from .config import Config

ORDER = ("Confirmed Buy", "Early Entry", "Watch", "None")


def regime_of(spy: pd.DataFrame | None) -> dict:
    if spy is None or len(spy) < 200:
        return dict(label="Unknown")
    c, a, b = float(spy.close.iloc[-1]), float(spy.close.iloc[-50:].mean()), float(spy.close.iloc[-200:].mean())
    return dict(label="Risk-off" if c < b else "Risk-on" if c > a else "Neutral", spy_close=round(c, 2), spy_sma50=round(a, 2), spy_sma200=round(b, 2))


def _flags(f: dict, plan: dict, cat: dict | None, regime: dict) -> list[str]:
    e = (cat or {}).get("earnings") or {}
    out = []
    if e.get("days_to") is not None and e["days_to"] <= 10:
        out.append(f"Earnings in {e['days_to']} day(s): gap risk")
    if (f["atr_pct"] or 9) < 0.8:
        out.append(f"Price barely moves ({f['atr_pct']:.1f}% a day): often a company with an agreed takeover")
    if (f["atr_pct"] or 0) > 6:
        out.append(f"Very volatile: average daily range {f['atr_pct']:.1f}%")
    if f["ext20"] > 3:
        out.append(f"Stretched {f['ext20']:.1f} ATR above the 20-day average")
    if (f["rsi"] or 0) > 75:
        out.append(f"Overbought: RSI {f['rsi']:.0f}")
    if plan["stop_pct"] > 10:
        out.append(f"Wide stop: {plan['stop_pct']:.1f}% below entry")
    if f["close"] < 5:
        out.append("Price below $5")
    if f["avg_dollar_vol"] < 10e6:
        out.append(f"Thin trading: ${f['avg_dollar_vol'] / 1e6:.1f}M a day")
    if "share offering filed" in (cat or {}).get("summary", ""):
        out.append("Recent share offering filing: dilution risk")
    if regime["label"] == "Risk-off":
        out.append("Market below its 200-day average")
    return out


def _record(symbol: str, name: str, d, f: dict, regime: dict, cfg: Config, cat: dict | None) -> dict:
    parts, why = analysis.technical(f)
    parts["catalyst"] = cat["score"] if cat else 0
    score = round(max(0.0, min(100.0, sum(parts.values()))), 1)
    plan = signals.build_plan(d, f)
    sig, sig_why, missing = signals.classify(f, score, plan, regime, ((cat or {}).get("earnings") or {}).get("days_to"), cfg)
    if sig == "Watch":
        plan = signals.build_plan(d, f, trigger=True)
    up = f["sma50"] is not None and f["close"] > f["sma50"]
    return f | dict(symbol=symbol, name=name, signal=sig, score=score, parts=parts, plan=plan, reasons=why, signal_why=sig_why,
                    upgrade_needs=missing, catalysts=cat, flags=_flags(f, plan, cat, regime),
                    bias="Bullish" if up and f["st_dir"] == 1 else "Bearish" if not up and f["st_dir"] == -1 else "Neutral")


def analyze_symbol(symbol: str, cfg: Config) -> dict | None:
    symbol = symbol.upper().replace(".", "-")
    df, spy = data.fetch_history(symbol), data.fetch_history("SPY")
    if df is None or len(df) < cfg.min_bars:
        return None
    d, f = analysis.features(df, spy)
    return _record(symbol, symbol, d, f, regime_of(spy), cfg, catalysts.fetch(symbol, cfg))


def session_of(prices: dict[str, pd.DataFrame]) -> pd.Timestamp:
    """The last session that SPY and nine stocks in ten have: Yahoo publishes a day's bars for a few stocks hours before the rest."""
    days = sorted(df.index[-1] for df in prices.values())
    day = days[len(days) // 10]
    return min(day, prices["SPY"].index[-1]) if "SPY" in prices else day


def rank(prices: dict, names: dict, listed: int, cfg: Config, keep: set[str] = frozenset(), fetch=catalysts.fetch, progress=None) -> dict:
    last = session_of(prices)
    prices = {s: df[df.index <= last] for s, df in prices.items()}
    spy = prices.get("SPY")
    regime = regime_of(spy)
    rows, analyzed = [], 0
    for s, df in prices.items():
        if s == "SPY" and "SPY" not in names or len(df) < cfg.min_bars or (last - df.index[-1]).days > 0:
            continue
        d, f = analysis.features(df, spy)
        analyzed += 1
        if s not in keep and (f["close"] < cfg.min_price or f["avg_dollar_vol"] < cfg.min_avg_dollar_volume):
            continue
        rows.append((sum(analysis.technical(f)[0].values()), s, d, f))
    rows.sort(key=lambda r: -r[0])
    recs = []
    for i, (_, s, d, f) in enumerate(rows):
        cat = fetch(s, cfg) if i < cfg.stage2_candidates or s in keep else None
        recs.append(_record(s, names.get(s, s), d, f, regime, cfg, cat))
        if progress and i < cfg.stage2_candidates and i % 10 == 9:
            progress(0.8 + 0.2 * i / cfg.stage2_candidates, f"catalysts {i + 1}/{min(cfg.stage2_candidates, len(rows))}")
    bonus = {"Confirmed Buy": cfg.bonus_confirmed, "Early Entry": cfg.bonus_early}
    top = sorted((r for r in recs if r["signal"] != "None"), key=lambda r: (-(r["score"] + bonus.get(r["signal"], 0)), -r["avg_dollar_vol"]))[:cfg.top_n]
    for i, r in enumerate(top, 1):
        r.update(rank=i, tier=1 if i <= 5 else 2 if i <= 12 else 3)
    alerts = [p | dict(symbol=r["symbol"], name=r["name"], close=r["close"], rvol=r["rvol"], avg_dollar_vol=r["avg_dollar_vol"])
              for r in sorted(recs, key=lambda r: -r["avg_dollar_vol"]) for p in r["patterns"]][:300]
    return dict(run_date=str(last.date()), regime=regime, universe_size=listed, analyzed=analyzed, liquid=len(rows),
                counts={k: sum(r["signal"] == k for r in recs) for k in ORDER}, top=top, alerts=alerts)


def run_scan(cfg: Config, progress=None, limit: int | None = None) -> dict:
    t0, say = time.time(), progress or (lambda fr, msg: None)
    names, listed = universe.load(cfg, log=lambda m: say(0.02, m))
    keep = set(universe.watchlist())
    symbols = [s for s in names if s in keep] + [s for s in names if s not in keep][:limit]
    prices = data.download_many(["SPY"] + symbols, cfg, progress=lambda fr, m: say(0.05 + 0.75 * fr, m))
    if "SPY" not in prices or len(prices) < 0.5 * len(symbols):
        raise RuntimeError(f"prices arrived for {len(prices)} of {len(symbols)} symbols; nothing saved, run it again later")
    run = rank(prices, names, listed, cfg, keep, progress=say)
    if run["analyzed"] < 0.5 * len(prices):
        raise RuntimeError(f"only {run['analyzed']} of {len(prices)} stocks had a bar for {run['run_date']}; nothing saved, run it again later")
    run["elapsed_sec"], run["requested"] = round(time.time() - t0, 1), len(symbols)
    say(1.0, f"saved {storage.save_run(run, cfg)}")
    return run
