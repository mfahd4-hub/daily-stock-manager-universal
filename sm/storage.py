from __future__ import annotations

import csv
import json
import math

import numpy as np

from .config import Config


def _plain(x):
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, np.generic):
        x = x.item()
    return None if isinstance(x, float) and not math.isfinite(x) else x


def list_runs(cfg: Config) -> list[str]:
    return sorted((p.stem for p in cfg.subdir("runs").glob("*.json")), reverse=True)


def load_run(date: str, cfg: Config) -> dict:
    return json.loads((cfg.subdir("runs") / f"{date}.json").read_text(encoding="utf-8"))


def save_run(run: dict, cfg: Config):
    run = _plain(run)
    (cfg.subdir("runs") / f"{run['run_date']}.json").write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
    path = cfg.subdir("exports") / f"top20_{run['run_date']}.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["rank", "tier", "symbol", "name", "signal", "score", "close", "chg_pct", "entry", "stop", "stop_pct", "t1", "t2", "t3",
                    "rr_t1", "rr_t2", "rr_t3", "target_basis", "rsi", "rvol", "trend", "momentum", "volume", "patterns", "catalyst",
                    "next_earnings", "catalysts", "risk_flags", "missing_for_confirmed"])
        for r in run["top"]:
            p, q, c = r["plan"], r["parts"], r.get("catalysts") or {}
            w.writerow([r["rank"], r["tier"], r["symbol"], r["name"], r["signal"], r["score"], round(r["close"], 2), r["chg_pct"], p["entry"], p["stop"],
                        p["stop_pct"], p["t1"], p["t2"], p["t3"], p["rr_t1"], p["rr_t2"], p["rr_t3"], " / ".join(p["target_basis"]),
                        round(r["rsi"] or 0, 1), round(r["rvol"] or 0, 2), q["trend"], q["momentum"], q["volume"], q["patterns"], q["catalyst"],
                        (c.get("earnings") or {}).get("next_date") or "", c.get("summary", ""), " | ".join(r["flags"]), " | ".join(r["upgrade_needs"])])
    return path
