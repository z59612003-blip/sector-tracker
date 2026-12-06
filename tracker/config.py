"""讀取 themes.yaml，並把股票代號轉成 Yahoo Finance 代號。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

MARKETS = ["US", "TW", "JP", "KR"]
MARKET_NAMES = {"US": "美股", "TW": "台股", "JP": "日股", "KR": "韓股"}

DEFAULT_SETTINGS = {
    "alert_day_pct": 3.0,
    "alert_excess_pct": 2.0,
    "alert_breadth": 0.6,
    "realert_step_pct": 2.0,
    "summary_top_n": 5,
    "news_per_theme": 10,
}


@dataclass
class Stock:
    code: str          # 使用者寫的代號，例如 2327、6981、AAPL
    name: str
    market: str        # US / TW / JP / KR
    candidates: list[str] = field(default_factory=list)  # 可能的 Yahoo 代號
    symbol: str | None = None  # 確認有資料的 Yahoo 代號


@dataclass
class Theme:
    id: str
    name: str
    news: dict[str, str]
    stocks: dict[str, list[Stock]]  # market -> stocks


@dataclass
class Config:
    settings: dict
    benchmarks: dict[str, Stock]
    themes: list[Theme]

    def all_stocks(self) -> list[Stock]:
        out = list(self.benchmarks.values())
        for t in self.themes:
            for lst in t.stocks.values():
                out.extend(lst)
        return out


def yahoo_candidates(code: str, market: str) -> list[str]:
    code = code.strip()
    if code.startswith("^") or "." in code:
        return [code]
    if market == "US":
        return [code.replace("/", "-")]
    if market == "JP":
        return [f"{code}.T"]
    if market == "TW":
        return [f"{code}.TW", f"{code}.TWO"]
    if market == "KR":
        return [f"{code}.KS", f"{code}.KQ"]
    return [code]


def parse_stock(entry, market: str) -> Stock:
    text = str(entry).strip()
    parts = text.split(None, 1)
    code = parts[0]
    name = parts[1].strip() if len(parts) > 1 else code
    # YAML 可能把 009150 這種代號讀成數字，補回前導 0
    if market == "KR" and code.isdigit():
        code = code.zfill(6)
    return Stock(code=code, name=name, market=market,
                 candidates=yahoo_candidates(code, market))


def load_config(path: str | Path) -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    settings = {**DEFAULT_SETTINGS, **(raw.get("settings") or {})}
    benchmarks = {m: parse_stock(v, m) for m, v in (raw.get("benchmarks") or {}).items()}
    themes = []
    seen_ids = set()
    for t in raw.get("themes") or []:
        tid = str(t["id"])
        if tid in seen_ids:
            raise ValueError(f"族群 id 重複：{tid}")
        seen_ids.add(tid)
        stocks = {}
        for m in MARKETS:
            if t.get(m):
                stocks[m] = [parse_stock(e, m) for e in t[m]]
        themes.append(Theme(id=tid, name=str(t["name"]),
                            news={k: str(v) for k, v in (t.get("news") or {}).items()},
                            stocks=stocks))
    return Config(settings=settings, benchmarks=benchmarks, themes=themes)
