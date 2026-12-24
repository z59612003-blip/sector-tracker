"""主程式：抓股價 → 算族群漲勢 → 判斷盤中/收盤 → 抓新聞 → 更新儀表板資料 → 發通知。

用法：
  python -m tracker.main            # 正常執行（GitHub 排程每小時跑一次）
  python -m tracker.main --test     # 測試：不管有沒有強勢族群，都發一則目前排行給你
  python -m tracker.main --demo     # 用模擬資料（不連網），檢查程式與儀表板
"""
from __future__ import annotations

import argparse
import json
import logging
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import alerts as al
from . import notify
from .config import MARKET_NAMES, MARKETS, load_config
from .metrics import compute
from .news import fetch_theme_news
from .prices import download_closes, resolve
from .sessions import status

log = logging.getLogger("tracker")
TPE = ZoneInfo("Asia/Taipei")
NEWS_TTL = timedelta(hours=2)
HISTORY_KEEP = 40


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def demo_closes(cfg, now_utc):
    """產生模擬股價：讓幾個族群明顯走強，方便檢查警示與儀表板。"""
    import pandas as pd

    rng = random.Random(7)
    days = pd.bdate_range(end=now_utc.astimezone(TPE).date(), periods=60)
    hot = {"passive": 4.5, "satellite": 3.8, "nuclear": 3.2, "photonics": 2.4}
    cold = {"solar": -2.5, "shipping": -1.8}
    out = {}

    def walk(sym, drift_today, drift_trend):
        px, vals = 100.0, []
        for i in range(len(days)):
            step = rng.gauss(drift_trend, 1.4)
            if i == len(days) - 1:
                step = drift_today + rng.gauss(0, 1.2)
            px *= 1 + step / 100
            vals.append(px)
        out[sym] = pd.Series(vals, index=days)

    for m, b in cfg.benchmarks.items():
        walk(b.candidates[0], 0.4, 0.05)
    for t in cfg.themes:
        today = hot.get(t.id, cold.get(t.id, rng.uniform(-0.8, 1.2)))
        trend = 0.35 if t.id in hot else (-0.25 if t.id in cold else 0.02)
        for lst in t.stocks.values():
            for st in lst:
                walk(st.candidates[-1] if st.market == "KR" else st.candidates[0], today, trend)
    return out


def demo_news(theme, now_utc):
    return [{"title": f"（示範新聞）{theme.name} 範例標題 {i + 1}", "link": "https://news.google.com/",
             "source": src, "lang": lang,
             "published": (now_utc - timedelta(hours=i * 3)).isoformat()}
            for i, (src, lang) in enumerate([("鉅亨網", "zh"), ("Seeking Alpha", "en"),
                                             ("日本経済新聞", "ja"), ("한국경제", "ko"), ("經濟日報", "zh")])]


def run(args) -> int:
    root = Path(args.root)
    cfg = load_config(root / "themes.yaml")
    data_path, state_path = root / "docs" / "data.json", root / "state" / "state.json"
    prev = load_json(data_path, {})
    state = load_json(state_path, {})
    now_utc = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    settings = cfg.settings

    # 1) 股價
    if args.demo:
        closes = demo_closes(cfg, now_utc)
    else:
        symbols = [c for st in cfg.all_stocks() for c in st.candidates]
        closes = download_closes(symbols)
        if not closes:
            log.error("完全抓不到股價（可能是 Yahoo 暫時故障），這次先跳過。")
            return 1
    missing = resolve(cfg.all_stocks(), closes)
    if missing and not args.demo:
        # 偶爾會因為同時下載太多而失敗，抓不到的再慢慢重試一次
        retry = [c for st in cfg.all_stocks() if st.symbol is None for c in st.candidates]
        closes.update(download_closes(retry, threads=False))
        missing = resolve(cfg.all_stocks(), closes)
    if missing:
        log.warning("以下 %d 支股票抓不到資料，請檢查 themes.yaml 的代號：\n  %s",
                    len(missing), "\n  ".join(missing))

    # 2) 族群漲勢
    result = compute(cfg, closes)
    statuses = {m: status(m, now_utc, result["markets"][m]["as_of"]) for m in MARKETS}
    if args.demo:
        statuses = {"US": "just_closed", "TW": "open", "JP": "open", "KR": "open"}
    for m in MARKETS:
        result["markets"][m]["status"] = statuses[m]
        result["markets"][m]["label"] = MARKET_NAMES[m]
    log.info("市場狀態：%s", statuses)

    # 3) 判斷通知
    alerts = al.find_intraday_alerts(result, statuses, state, settings)
    summaries = al.find_summaries(result, statuses, state)

    # 4) 新聞（太久沒更新、剛觸發警示、或收盤摘要前幾名的族群才重抓）
    prev_news = {t["id"]: t for t in prev.get("themes", [])}
    urgent = {a["theme"]["id"] for a in alerts}
    for m in summaries:
        ranked = sorted((t for t in result["themes"] if m in t["markets"]),
                        key=lambda t: t["markets"][m]["score"], reverse=True)
        urgent |= {t["id"] for t in ranked[:settings["summary_top_n"]]}
    news = {}
    theme_by_id = {t.id: t for t in cfg.themes}
    for t in result["themes"]:
        p = prev_news.get(t["id"], {})
        updated = p.get("news_updated")
        stale = (not updated or now_utc - datetime.fromisoformat(updated) > NEWS_TTL)
        if args.no_news:
            news[t["id"]], t["news_updated"] = p.get("news", []), updated
        elif args.demo:
            news[t["id"]], t["news_updated"] = demo_news(theme_by_id[t["id"]], now_utc), now_utc.isoformat()
        elif stale or t["id"] in urgent or args.force_news or args.test:
            news[t["id"]] = fetch_theme_news(theme_by_id[t["id"]], settings["news_per_theme"], now_utc)
            t["news_updated"] = now_utc.isoformat()
        else:
            news[t["id"]], t["news_updated"] = p.get("news", []), updated
        t["news"] = news[t["id"]]

    # 5) 通知
    now_label = now_utc.astimezone(TPE).strftime("%m/%d %H:%M")
    dash = args.dashboard_url
    history = state.setdefault("history", [])
    messages = []
    if alerts:
        messages.append(al.build_alert_message(alerts, result, news, now_label, dash))
        for a in alerts:
            history.insert(0, {"time": now_utc.isoformat(), "market": a["market"],
                               "theme": a["theme"]["name"], "r1d": a["data"]["r1d"],
                               "type": "再走強" if a["repeat"] else "盤中強勢"})
    for m in summaries:
        messages.append(al.build_summary_message(m, result, news, settings["summary_top_n"], dash))
    if args.test:
        msg = "✅ <b>族群漲勢追蹤：設定成功！</b>\n之後盤中有族群大漲、以及每個市場收盤後，都會通知你。"
        for m in MARKETS:
            if any(m in t["markets"] for t in result["themes"]):
                msg += "\n\n" + al.build_summary_message(m, result, news, 3, None)
        if dash:
            msg += f'\n\n📊 <a href="{dash}">打開儀表板</a>'
        messages.append(msg)
    del history[HISTORY_KEEP:]

    if args.no_notify:
        for msg in messages:
            log.info("（未發送）\n%s", notify.html_to_text(msg))
    else:
        for msg in messages:
            notify.send(msg, state)
    log.info("盤中警示 %d 則、收盤摘要 %s", len(alerts), summaries or "無")

    # 6) 存檔
    days = {(now_utc - timedelta(days=i)).astimezone(TPE).date().isoformat() for i in range(-1, 4)}
    al.prune_state(state, days)
    state.pop("telegram_chat_id", None)  # state.json 會公開，不能放聊天 ID
    data = {"generated_at": now_utc.isoformat(), "markets": result["markets"],
            "themes": result["themes"], "history": history, "missing": missing,
            "settings": settings}
    data_path.parent.mkdir(parents=True, exist_ok=True)
    data_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def main():
    import os

    ap = argparse.ArgumentParser(description="美台日韓 族群漲勢追蹤")
    ap.add_argument("--root", default=".")
    ap.add_argument("--test", action="store_true", help="發一則測試訊息（含目前排行）")
    ap.add_argument("--demo", action="store_true", help="用模擬資料，不連網")
    ap.add_argument("--no-notify", action="store_true", help="不發通知，只印出訊息")
    ap.add_argument("--no-news", action="store_true", help="不抓新聞")
    ap.add_argument("--force-news", action="store_true", help="所有族群都重抓新聞")
    ap.add_argument("--now", help="模擬目前時間（ISO 格式，測試用）")
    ap.add_argument("--dashboard-url", default=os.environ.get("DASHBOARD_URL"))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raise SystemExit(run(args))


if __name__ == "__main__":
    main()
