#!/usr/bin/env python
"""Command-line scanner. Run once per day after the US close (e.g. 4:30pm ET or later).

  python run_scan.py                 # full universe scan, saves data/runs/<date>.json
  python run_scan.py --limit 300     # quick test on the first 300 symbols
  python run_scan.py --ticker NVDA AMD   # analyze specific tickers (no save)
"""
import argparse

from sm.config import load_config
from sm.scanner import analyze_symbol, run_scan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="limit universe size (testing)")
    ap.add_argument("--ticker", nargs="+", help="analyze these tickers only (prints, does not save)")
    ap.add_argument("--no-cache", action="store_true", help="ignore the same-day price cache")
    a = ap.parse_args()
    cfg = load_config()
    if a.no_cache:
        cfg.use_price_cache = False

    if a.ticker:
        for t in a.ticker:
            r = analyze_symbol(t, cfg)
            if not r:
                print(f"{t}: not enough data")
                continue
            p = r["plan"]
            print(f"\n{r['symbol']}  {r['signal']}  score {r['score']}  close {r['close']:.2f}")
            print(f"  entry {p['entry']}  stop {p['stop']}  T1 {p['t1']}  T2 {p['t2']}  T3 {p['t3']}  R/R(T2) {p['rr_t2']}")
            for fl in r["flags"]:
                print("  !", fl)
        return

    def prog(fr, msg):
        print(f"[{fr*100:5.1f}%] {msg}", flush=True)

    run = run_scan(cfg, progress=prog, limit=a.limit)
    print(f"\nRegime: {run['regime']['label']} | analyzed {run['analyzed']} stocks | saved run {run['run_date']}\n")
    print(f"{'#':>2} {'Sym':<6} {'Signal':<14} {'Score':>5} {'Entry':>8} {'Stop':>8} {'T1':>8} {'T2':>8} {'RR2':>4}")
    for r in run["top"]:
        p = r["plan"]
        print(f"{r['rank']:>2} {r['symbol']:<6} {r['signal']:<14} {r['score']:>5.1f} {p['entry']:>8.2f} "
              f"{p['stop']:>8.2f} {p['t1']:>8.2f} {p['t2']:>8.2f} {p['rr_t2']:>4.1f}")


if __name__ == "__main__":
    main()
