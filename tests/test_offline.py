"""Runs without a network: random price paths through the whole ranking, then the README's rules are checked on the output."""
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sm import scanner, storage  # noqa: E402
from sm.config import Config  # noqa: E402

rng = np.random.default_rng(5)
idx = pd.bdate_range("2025-01-02", periods=420)


def path(drift, vol):
    c = 40 * np.exp(np.cumsum(rng.normal(drift, vol, len(idx))))
    o = c * np.exp(rng.normal(0, vol / 3, len(idx)))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c) * (1 + rng.random(len(idx)) * vol), low=np.minimum(o, c) * (1 - rng.random(len(idx)) * vol),
                             close=c, volume=rng.lognormal(14, 0.4, len(idx))), index=idx)


cfg = Config(data_dir=tempfile.mkdtemp())
names = {f"T{i}": f"Test {i}" for i in range(400)}
prices = {s: path(rng.normal(0.0008, 0.0008), rng.uniform(0.01, 0.03)) for s in names} | {"SPY": path(0.0005, 0.008)}
run = scanner.rank(prices, names, 400, cfg, fetch=lambda s, c: dict(score=2, summary="", errors=[], earnings={"days_to": 1} if s == "T7" else {}))
top = run["top"]
assert top and [r["rank"] for r in top] == list(range(1, len(top) + 1)), "ranking"
need = cfg.confirm_min_score + (cfg.risk_off_score_penalty if run["regime"]["label"] == "Risk-off" else 0)
for r in top:
    p, q = r["plan"], r["parts"]
    assert p["stop"] < p["entry"] < p["t1"] < p["t2"] < p["t3"], (r["symbol"], p)
    assert 0 <= q["trend"] <= 25 and 0 <= q["momentum"] <= 20 and -8 <= q["volume"] <= 20 and -12 <= q["patterns"] <= 15, q
    assert r["score"] == max(0, min(100, sum(q.values())))
    if r["signal"] == "Confirmed Buy":
        assert r["score"] >= need and r["close"] > max(r["sma50"], r["sma200"]) and r["st_dir"] == 1 and r["macd_hist"] > 0
        assert 45 <= r["rsi"] <= 78 and r["close"] > r["chand_long"] and p["rr_t1"] >= 1 and p["rr_t2"] >= 2 and not r["upgrade_needs"]
assert all(r["signal"] == "Watch" for r in top if r["symbol"] == "T7"), "earnings within two days must downgrade"
# Yahoo publishes a session's daily bars for a few stocks hours before the rest: everyone must be judged on the last session most of the market has.
fetch = lambda s, c: dict(score=2, summary="", errors=[], earnings={})  # noqa: E731
early = {s: df if i < 20 or s == "SPY" else df.iloc[:-1] for i, (s, df) in enumerate(prices.items())}
partial = scanner.rank(early, names, 400, cfg, fetch=fetch)
assert partial["run_date"] == str(idx[-2].date()) and partial["analyzed"] == 400, ("partial day", partial["run_date"], partial["analyzed"])
lagging = scanner.rank(prices | {"SPY": prices["SPY"].iloc[:-1]}, names, 400, cfg, fetch=fetch)
assert lagging["run_date"] == str(idx[-2].date()) and lagging["analyzed"] == 400, ("index a day behind", lagging["run_date"], lagging["analyzed"])
halted = scanner.rank(prices | {"T3": prices["T3"].iloc[:-9]}, names, 400, cfg, fetch=fetch)
assert halted["run_date"] == str(idx[-1].date()) and halted["analyzed"] == 399, ("one halted stock", halted["run_date"], halted["analyzed"])
csv = storage.save_run(run | dict(elapsed_sec=0), cfg)
assert storage.load_run(storage.list_runs(cfg)[0], cfg)["top"][0]["symbol"] == top[0]["symbol"] and len(csv.read_text("utf-8-sig").splitlines()) == len(top) + 1
print("offline checks passed:", run["counts"], run["regime"]["label"])
