from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    sec_user_agent: str = ""
    top_n: int = 20
    min_price: float = 2.0
    min_avg_dollar_volume: float = 3_000_000
    stage2_candidates: int = 80
    account_size: float = 25_000
    risk_per_trade_pct: float = 1.0
    include_etfs: bool = False
    min_bars: int = 120
    confirm_min_score: float = 60
    early_min_score: float = 45
    watch_min_score: float = 38
    risk_off_score_penalty: float = 8
    min_rr_t1: float = 1.0
    min_rr_t2: float = 2.0
    bonus_confirmed: float = 10
    bonus_early: float = 5
    download_chunk: int = 100
    use_price_cache: bool = True
    data_dir: str = "data"

    def subdir(self, name: str) -> Path:
        p = ROOT / self.data_dir / name
        p.mkdir(parents=True, exist_ok=True)
        return p


def load_config(path: Path | None = None) -> Config:
    cfg = Config()
    raw = json.loads((path or ROOT / "config.json").read_text(encoding="utf-8"))
    for f in fields(cfg):
        if f.name in raw:
            setattr(cfg, f.name, raw[f.name])
    if os.environ.get("SEC_USER_AGENT"):
        cfg.sec_user_agent = os.environ["SEC_USER_AGENT"]
    return cfg
