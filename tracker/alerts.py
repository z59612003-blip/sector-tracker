"""決定要通知哪些族群（盤中強勢、收盤摘要），並組成通知訊息。"""
from __future__ import annotations

from html import escape

from .config import MARKET_NAMES, MARKETS


def fmt(v, digits=1) -> str:
    if v is None:
        return "—"
    return f"{'+' if v > 0 else ''}{v:.{digits}f}%"


def arrow(v) -> str:
    if v is None:
        return ""
    return "▲" if v > 0 else ("▼" if v < 0 else "")


def find_intraday_alerts(result: dict, statuses: dict, state: dict, settings: dict) -> list[dict]:
    """盤中：族群今日漲幅、超額報酬、上漲家數都過門檻才通知；同一天再多漲 realert_step 才再通知。"""
    alerts = []
    for t in result["themes"]:
        for m, d in t["markets"].items():
            if statuses.get(m) != "open":
                continue
            if d["n_fresh"] < 2 or d["r1d"] is None:
                continue
            if (d["r1d"] >= settings["alert_day_pct"]
                    and d["excess1d"] >= settings["alert_excess_pct"]
                    and (d["breadth"] or 0) >= settings["alert_breadth"]):
                day = result["markets"][m]["as_of"]
                key = f"{day}|{m}|{t['id']}"
                last = state.setdefault("alerted", {}).get(key)
                if last is not None and d["r1d"] < last + settings["realert_step_pct"]:
                    continue
                state["alerted"][key] = d["r1d"]
                alerts.append({"theme": t, "market": m, "data": d, "repeat": last is not None})
    return alerts


def find_summaries(result: dict, statuses: dict, state: dict) -> list[str]:
    """收盤後每個市場每天只發一次摘要。"""
    out = []
    done = state.setdefault("summarized", {})
    for m in MARKETS:
        day = result["markets"][m]["as_of"]
        if statuses.get(m) == "just_closed" and done.get(m) != day:
            done[m] = day
            out.append(m)
    return out


def prune_state(state: dict, keep_days: set[str]):
    state["alerted"] = {k: v for k, v in state.get("alerted", {}).items()
                        if k.split("|")[0] in keep_days}


def _news_lines(theme_news: list[dict], k: int) -> list[str]:
    lines = []
    for n in theme_news[:k]:
        src = f"（{escape(n['source'])}）" if n.get("source") else ""
        lines.append(f'📰 <a href="{escape(n["link"], quote=True)}">{escape(n["title"])}</a>{src}')
    return lines


def leaders(d: dict, k: int = 3) -> str:
    return "、".join(f"{escape(x['name'])} {fmt(x['r1d'])}" for x in d["members"][:k])


def build_alert_message(alerts: list[dict], result: dict, news: dict, now_label: str,
                        dashboard_url: str | None) -> str:
    parts = [f"🔥 <b>盤中強勢族群</b>（{now_label}）"]
    for a in alerts:
        t, m, d = a["theme"], a["market"], a["data"]
        bench = result["markets"][m]["bench"]
        tag = "再走強" if a["repeat"] else MARKET_NAMES[m]
        parts.append("")
        parts.append(f"<b>{escape(t['name'])}</b>｜{tag}")
        parts.append(f"今日 {fmt(d['r1d'])}（大盤 {fmt(bench['r1d'] if bench else None)}）"
                     f"｜5日 {fmt(d['r5d'])}｜上漲 {round((d['breadth'] or 0) * d['n_fresh'])}/{d['n_fresh']}")
        parts.append(f"領漲：{leaders(d)}")
        parts.extend(_news_lines(news.get(t["id"], []), 2))
    if dashboard_url:
        parts += ["", f'📊 <a href="{escape(dashboard_url, quote=True)}">打開儀表板</a>']
    return "\n".join(parts)


def build_summary_message(market: str, result: dict, news: dict, top_n: int,
                          dashboard_url: str | None) -> str:
    rows = [(t, t["markets"][market]) for t in result["themes"] if market in t["markets"]]
    rows.sort(key=lambda x: x[1]["score"], reverse=True)
    info = result["markets"][market]
    bench = info["bench"]
    head = f"📊 <b>{MARKET_NAMES[market]}收盤 族群強弱</b>（{info['as_of']}）"
    if bench:
        head += f"\n{escape(bench['name'])} {fmt(bench['r1d'])}｜5日 {fmt(bench['r5d'])}"
    parts = [head, "", "<b>強勢前幾名</b>"]
    for i, (t, d) in enumerate(rows[:top_n], 1):
        parts.append(f"{i}. <b>{escape(t['name'])}</b> {arrow(d['r1d'])}{fmt(d['r1d'])}"
                     f"｜5日 {fmt(d['r5d'])}｜20日 {fmt(d['r20d'])}")
        parts.append(f"　領漲：{leaders(d, 2)}")
    if rows[:top_n]:
        t0 = rows[0][0]
        lines = _news_lines(news.get(t0["id"], []), 2)
        if lines:
            parts += ["", f"<b>{escape(t0['name'])} 最新消息</b>", *lines]
    weak = [r for r in rows[::-1][:3] if r not in rows[:top_n]]
    if weak:
        parts += ["", "<b>最弱</b>"]
        for t, d in weak:
            parts.append(f"• {escape(t['name'])} {fmt(d['r1d'])}｜5日 {fmt(d['r5d'])}")
    if dashboard_url:
        parts += ["", f'📊 <a href="{escape(dashboard_url, quote=True)}">打開儀表板看全部族群與新聞</a>']
    return "\n".join(parts)
