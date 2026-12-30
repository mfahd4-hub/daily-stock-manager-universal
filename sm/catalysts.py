"""Earnings, headline tone and analyst changes from Yahoo Finance, filings from SEC EDGAR. Score -10 to +20."""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd
import requests

from .config import Config

POS = re.compile(r"\b(beats?|tops?|raises?|raised|surges?|soars?|jumps?|record|upgrades?|upgraded|approval|approved|wins?|awarded|buyback|"
                 r"outperform|strong|partnership|expands?)\b", re.I)
NEG = re.compile(r"\b(miss(es|ed)?|cuts?|lowers?|lowered|plunges?|falls?|drops?|slumps?|downgrades?|downgraded|lawsuit|sues?|probe|"
                 r"investigation|recall|offering|dilution|bankruptcy|fraud|weak|warns?|halts?)\b", re.I)
DILUTION, LATE = ("S-3", "S-1", "424B"), ("NT 10-K", "NT 10-Q")
_cik: dict[str, int] = {}


def _earnings(t, today) -> dict:
    df = t.get_earnings_dates(limit=8)
    if df is None or df.empty:
        return {}
    days = pd.Series([x.date() for x in df.index], index=df.index)
    ahead = days[(days >= today) & df["Reported EPS"].isna()]
    done = df[df["Reported EPS"].notna() & df["EPS Estimate"].notna()].sort_index(ascending=False)
    out = {}
    if len(ahead):
        nxt = min(ahead)
        out.update(next_date=str(nxt), days_to=(nxt - today).days)
    if len(done):
        rep, est = float(done["Reported EPS"].iloc[0]), float(done["EPS Estimate"].iloc[0])
        out.update(last_date=str(done.index[0].date()), last_surprise_pct=round((rep - est) / max(abs(est), 0.01) * 100, 1))
    return out


def _news(t, today) -> dict:
    items = []
    for n in t.get_news(count=12) or []:
        c = n.get("content") or n
        title, when = c.get("title") or "", (c.get("pubDate") or "")[:10]
        if not title:
            continue
        items.append(dict(title=title, link=(c.get("canonicalUrl") or {}).get("url"), publisher=(c.get("provider") or {}).get("displayName"),
                          age_days=(today - dt.date.fromisoformat(when)).days if when else None,
                          sentiment=max(-1, min(1, bool(POS.search(title)) - bool(NEG.search(title))))))
    return dict(items=items, net_3d=sum(i["sentiment"] for i in items if i["age_days"] is not None and i["age_days"] <= 3))


def _analyst(t, today) -> dict:
    df = t.upgrades_downgrades
    if df is None or df.empty:
        return dict(up=0, down=0, recent=[])
    df = df[df.index >= pd.Timestamp(today) - pd.Timedelta(days=21)]
    return dict(up=int((df.Action == "up").sum()), down=int((df.Action == "down").sum()),
                recent=[dict(date=str(i.date()), firm=r.Firm, action=r.Action, to=r.ToGrade, was=r.FromGrade) for i, r in df.head(10).iterrows()])


def _sec(symbol: str, cfg: Config, today) -> dict:
    if "@" not in cfg.sec_user_agent or "example.com" in cfg.sec_user_agent:
        raise RuntimeError("SEC skipped: set sec_user_agent to a real contact address")
    head = {"User-Agent": cfg.sec_user_agent}
    if not _cik:
        r = requests.get("https://www.sec.gov/files/company_tickers.json", headers=head, timeout=30)
        r.raise_for_status()
        _cik.update({v["ticker"].upper(): v["cik_str"] for v in r.json().values()})
    if symbol not in _cik:
        return dict(filings=[])
    cik = _cik[symbol]
    r = requests.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers=head, timeout=30)
    r.raise_for_status()
    f = r.json()["filings"]["recent"]
    return dict(filings=[dict(form=a, date=b, items=i, url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{n.replace('-', '')}/{p}")
                         for a, b, n, p, i in zip(f["form"], f["filingDate"], f["accessionNumber"], f["primaryDocument"], f["items"])
                         if (today - dt.date.fromisoformat(b)).days <= 30])


def fetch(symbol: str, cfg: Config) -> dict:
    import yfinance as yf
    t, today = yf.Ticker(symbol), pd.Timestamp.now(tz="America/New_York").date()
    out, errors = {}, []
    for k, fn in (("earnings", lambda: _earnings(t, today)), ("news", lambda: _news(t, today)), ("analyst", lambda: _analyst(t, today)),
                  ("sec", lambda: _sec(symbol, cfg, today))):
        try:
            out[k] = fn()
        except Exception as e:  # noqa: BLE001
            out[k] = {}
            errors.append(f"{k}: {str(e)[:80] or type(e).__name__}")
    pts, notes = 0.0, []
    e, a, n = out["earnings"], out["analyst"], out["news"]
    s = e.get("last_surprise_pct")
    if s is not None and (today - dt.date.fromisoformat(e["last_date"])).days <= 45:
        pts += 6 if s >= 15 else 4 if s >= 5 else -4 if s <= -5 else 0
        notes.append(f"EPS surprise {s:+.0f}%")
    if e.get("days_to") is not None and e["days_to"] <= 14:
        notes.append(f"earnings in {e['days_to']}d")
    pts += max(-4.0, min(5.0, 1.5 * n.get("net_3d", 0)))
    if n.get("net_3d"):
        notes.append(f"news tone {n['net_3d']:+d}")
    pts += max(-4, min(5, 2 * (a.get("up", 0) - a.get("down", 0))))
    if a.get("up") or a.get("down"):
        notes.append(f"analysts {a['up']} up / {a['down']} down")
    forms = {x["form"] for x in out["sec"].get("filings", [])}
    if any(x.startswith("SC 13D") or x.startswith("SCHEDULE 13D") for x in forms):
        pts, notes = pts + 4, notes + ["13D stake"]
    if any(x.startswith(DILUTION) for x in forms):
        pts, notes = pts - 4, notes + ["share offering filed"]
    if forms & set(LATE):
        pts, notes = pts - 6, notes + ["late filing"]
    return out | dict(score=round(max(-10.0, min(20.0, pts)), 1), summary="; ".join(notes), errors=errors)
