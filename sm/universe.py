"""US-listed common stocks from the Nasdaq Trader directories, narrowed by one liquidity query to Yahoo's screener."""
from __future__ import annotations

import io
import re

import pandas as pd
import requests

from .config import ROOT, Config

BASE = "https://www.nasdaqtrader.com/dynamic/SymDir/"
NOT_COMMON = re.compile(r"\b(?:warrants?|rights?|units?|preferred|preference|notes?|debentures?|bonds?|trust preferred|"
                        r"subordinated|perpetual|contingent value)\b|%", re.I)


def _read(name: str) -> pd.DataFrame:
    r = requests.get(BASE + name, timeout=60)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text), sep="|", dtype=str, keep_default_na=False)
    return df[~df.iloc[:, 0].str.startswith("File Creation Time")]


def directory(cfg: Config) -> dict[str, str]:
    a = _read("nasdaqlisted.txt").rename(columns={"Symbol": "symbol"})
    b = _read("otherlisted.txt").rename(columns={"ACT Symbol": "symbol"})
    df = pd.concat([x[["symbol", "Security Name", "Test Issue", "ETF"]] for x in (a, b)])
    df = df[(df["Test Issue"] == "N") & df.symbol.str.fullmatch(r"[A-Z]+(\.[A-Z])?")]
    if not cfg.include_etfs:
        df = df[df.ETF != "Y"]
    df = df[~df["Security Name"].str.contains(NOT_COMMON)]
    return {s.replace(".", "-"): re.split(r" - |\bCommon Stock|\bOrdinary Shares|\bAmerican Depositary", n)[0].strip(" ,")
            for s, n in zip(df.symbol, df["Security Name"])}


def liquid(cfg: Config) -> set[str]:
    """Symbols whose price x 3-month average volume reaches half the liquidity floor (the exact 20-day floor is applied later)."""
    import yfinance as yf
    q = yf.EquityQuery("and", [yf.EquityQuery("eq", ["region", "us"]),
                               yf.EquityQuery("is-in", ["exchange", "NMS", "NGM", "NCM", "NYQ", "ASE"]),
                               yf.EquityQuery("gte", ["intradayprice", cfg.min_price * 0.8]),
                               yf.EquityQuery("gt", ["avgdailyvol3m", 10_000])])
    out, off, total = set(), 0, 1
    while off < total:
        page = yf.screen(q, offset=off, size=250, sortField="ticker", sortAsc=True)
        total = page.get("total", 0)
        quotes = page.get("quotes", [])
        if not quotes:
            break
        for x in quotes:
            dv = (x.get("regularMarketPrice") or 0) * (x.get("averageDailyVolume3Month") or 0)
            if dv >= cfg.min_avg_dollar_volume * 0.5:
                out.add(x["symbol"])
        off += len(quotes)
    return out


def watchlist() -> list[str]:
    p = ROOT / "watchlist.txt"
    text = "\n".join(l.split("#")[0] for l in p.read_text(encoding="utf-8").splitlines()) if p.exists() else ""
    return [t.upper().replace(".", "-") for t in re.split(r"[\s,;]+", text) if t]


def load(cfg: Config, log=print) -> tuple[dict[str, str], int]:
    names = directory(cfg)
    listed = len(names)
    try:
        ok = liquid(cfg)
        if len(ok) < 500:
            raise RuntimeError(f"screener returned only {len(ok)} symbols")
        names = {s: n for s, n in names.items() if s in ok}
        log(f"universe: {listed} common stocks listed, {len(names)} liquid enough to download")
    except Exception as e:  # noqa: BLE001
        log(f"liquidity query unavailable ({type(e).__name__}: {e}); downloading all {listed} symbols")
    for s in watchlist():
        names.setdefault(s, s)
    return names, listed
