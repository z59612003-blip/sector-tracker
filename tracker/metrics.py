"""族群漲勢計算：等權平均漲幅、上漲家數比例、相對大盤強度、綜合分數。"""
from __future__ import annotations

from collections import Counter
from statistics import mean

import pandas as pd

from .config import MARKETS, Config


def _ret(s: pd.Series, back: int) -> float:
    base = s.iloc[-1 - back] if len(s) > back else s.iloc[0]
    return (s.iloc[-1] / base - 1) * 100


def stock_stats(s: pd.Series) -> dict:
    return {
        "price": round(float(s.iloc[-1]), 4),
        "r1d": round(_ret(s, 1), 2),
        "r5d": round(_ret(s, 5), 2),
        "r20d": round(_ret(s, 20), 2),
        "above_ma20": bool(s.iloc[-1] >= s.iloc[-20:].mean()),
        "as_of": s.index[-1].date().isoformat(),
    }


def _avg(vals):
    vals = [v for v in vals if v is not None]
    return round(mean(vals), 2) if vals else None


def market_as_of(cfg: Config, closes: dict, market: str) -> str | None:
    dates = []
    for st in cfg.all_stocks():
        if st.market == market and st.symbol and st.symbol in closes:
            dates.append(closes[st.symbol].index[-1].date().isoformat())
    if not dates:
        return None
    return Counter(dates).most_common(1)[0][0]


def compute(cfg: Config, closes: dict) -> dict:
    """回傳 {"markets": {...}, "themes": [...]}，themes 已依綜合分數由強到弱排序。"""
    markets = {}
    for m in MARKETS:
        bench = cfg.benchmarks.get(m)
        b = None
        if bench and bench.symbol in closes:
            b = stock_stats(closes[bench.symbol])
            b["name"] = bench.name
        markets[m] = {"as_of": market_as_of(cfg, closes, m), "bench": b}

    themes_out = []
    for t in cfg.themes:
        per_market = {}
        for m, stocks in t.stocks.items():
            members = []
            for st in stocks:
                if not st.symbol or st.symbol not in closes:
                    continue
                d = stock_stats(closes[st.symbol])
                d.update(code=st.code, name=st.name, symbol=st.symbol)
                d["fresh"] = d["as_of"] == markets[m]["as_of"]
                members.append(d)
            if not members:
                continue
            fresh = [x for x in members if x["fresh"]]
            r1d = _avg([x["r1d"] for x in fresh])
            r5d = _avg([x["r5d"] for x in members])
            r20d = _avg([x["r20d"] for x in members])
            bench = markets[m]["bench"] or {"r1d": 0.0, "r5d": 0.0, "r20d": 0.0}
            ex1 = round((r1d or 0) - bench["r1d"], 2)
            ex5 = round((r5d or 0) - bench["r5d"], 2)
            ex20 = round((r20d or 0) - bench["r20d"], 2)
            per_market[m] = {
                "n": len(members),
                "n_fresh": len(fresh),
                "r1d": r1d, "r5d": r5d, "r20d": r20d,
                "excess1d": ex1, "excess5d": ex5, "excess20d": ex20,
                "breadth": round(sum(1 for x in fresh if x["r1d"] > 0) / len(fresh), 2) if fresh else None,
                "above_ma20": round(sum(1 for x in members if x["above_ma20"]) / len(members), 2),
                "score": round(0.5 * ex1 + 0.3 * ex5 + 0.2 * ex20, 2),
                "members": sorted(members, key=lambda x: x["r1d"], reverse=True),
            }
        if not per_market:
            continue
        themes_out.append({
            "id": t.id,
            "name": t.name,
            "score": round(mean(v["score"] for v in per_market.values()), 2),
            "markets": per_market,
        })

    themes_out.sort(key=lambda x: x["score"], reverse=True)
    return {"markets": markets, "themes": themes_out}
