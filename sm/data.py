"""Daily prices from Yahoo Finance: split-adjusted traded prices, not dividend-adjusted, so levels match a broker's chart."""
from __future__ import annotations

import datetime as dt
import pickle
import time

import pandas as pd

from .config import Config

COLS = ["open", "high", "low", "close", "volume"]


def drop_unfinished(df: pd.DataFrame, now: pd.Timestamp | None = None) -> pd.DataFrame:
    now = now or pd.Timestamp.now(tz="America/New_York")
    if len(df) and df.index[-1].date() == now.date() and now.time() < dt.time(16, 15):
        return df.iloc[:-1]
    return df


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)[COLS].dropna(subset=COLS[:4])
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return drop_unfinished(df[(df.close > 0) & (df.high >= df.low)].astype(float))


def fetch_history(symbol: str, period: str = "2y") -> pd.DataFrame | None:
    import yfinance as yf
    df = yf.Ticker(symbol).history(period=period, interval="1d", auto_adjust=False)
    return None if df is None or df.empty else _clean(df)


def download_many(symbols: list[str], cfg: Config, progress=None, period: str = "2y") -> dict[str, pd.DataFrame]:
    import yfinance as yf
    today = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
    cache = cfg.subdir("cache") / f"prices_{today}.pkl"
    out: dict[str, pd.DataFrame] = pickle.loads(cache.read_bytes()) if cfg.use_price_cache and cache.exists() else {}
    todo = [s for s in symbols if s not in out]
    for i in range(0, len(todo), cfg.download_chunk):
        part = todo[i:i + cfg.download_chunk]
        size = len(part)
        for wait in (20, 60, 120, 240, 0):
            raw = yf.download(part, period=period, interval="1d", auto_adjust=False, group_by="ticker", threads=True, progress=False)
            for s in part:
                if raw is not None and s in raw.columns.get_level_values(0):
                    df = _clean(raw[s])
                    if len(df):
                        out[s] = df
            part = [s for s in part if s not in out]
            if len(part) <= 0.2 * size or not wait:      # a few unknown symbols are normal; many missing means throttling
                break
            print(f"  {len(part)} of {size} missing, waiting {wait}s", flush=True)
            time.sleep(wait)
        if progress:
            progress(min(1.0, (i + size) / max(len(todo), 1)), f"prices {i + size}/{len(todo)}")
        time.sleep(1)
    if cfg.use_price_cache:
        cache.write_bytes(pickle.dumps(out))
    return {s: out[s] for s in symbols if s in out}
