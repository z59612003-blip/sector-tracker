"""基本邏輯測試：python -m pytest tests  或  python tests/test_logic.py"""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tracker import alerts as al  # noqa: E402
from tracker.config import load_config, yahoo_candidates  # noqa: E402
from tracker.metrics import compute  # noqa: E402
from tracker.news import merge, parse_rss  # noqa: E402
from tracker.prices import resolve  # noqa: E402
from tracker.sessions import status  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def test_candidates():
    assert yahoo_candidates("2327", "TW") == ["2327.TW", "2327.TWO"]
    assert yahoo_candidates("009150", "KR") == ["009150.KS", "009150.KQ"]
    assert yahoo_candidates("6981", "JP") == ["6981.T"]
    assert yahoo_candidates("BRK/B", "US") == ["BRK-B"]


def test_sessions():
    # 2026-12-07 是星期一。台北 10:00 = UTC 02:00
    t = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)
    assert status("TW", t, "2026-12-07") == "open"
    assert status("TW", t, "2026-12-04") == "closed"          # 今天沒有資料 = 休市
    assert status("TW", datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc), "2026-12-07") == "just_closed"
    # 紐約 12/7 11:00 (冬令 UTC-5) = UTC 16:00
    assert status("US", datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc), "2026-12-07") == "open"
    assert status("US", datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc), "2026-12-07") == "just_closed"
    # 週六
    assert status("JP", datetime(2026, 12, 5, 2, 0, tzinfo=timezone.utc), "2026-12-05") == "closed"


def _series(vals):
    return pd.Series(vals, index=pd.bdate_range(end="2026-12-07", periods=len(vals)))


def _setup(today_pct):
    cfg = load_config(ROOT / "themes.yaml")
    cfg.themes = [t for t in cfg.themes if t.id == "passive"]
    closes = {}
    base = [100.0] * 25
    closes["^TWII"] = _series(base + [100.5])
    for st in cfg.themes[0].stocks["TW"]:
        closes[st.candidates[0]] = _series(base + [100 * (1 + today_pct / 100)])
    for b in cfg.benchmarks.values():
        closes.setdefault(b.candidates[0], _series(base + [100.0]))
    resolve(cfg.all_stocks(), closes)
    return cfg, closes


def test_metrics_and_alerts():
    cfg, closes = _setup(4.0)
    res = compute(cfg, closes)
    d = res["themes"][0]["markets"]["TW"]
    assert d["r1d"] == 4.0 and d["breadth"] == 1.0 and d["excess1d"] == 3.5
    state = {}
    statuses = {"TW": "open"}
    a1 = al.find_intraday_alerts(res, statuses, state, cfg.settings)
    assert len(a1) == 1
    # 同一天、沒有再多漲 2% → 不重複通知
    assert al.find_intraday_alerts(res, statuses, state, cfg.settings) == []
    # 再漲到 +6.5% → 再通知一次
    cfg2, closes2 = _setup(6.5)
    res2 = compute(cfg2, closes2)
    a2 = al.find_intraday_alerts(res2, statuses, state, cfg.settings)
    assert len(a2) == 1 and a2[0]["repeat"]
    # 收盤摘要每天只發一次
    assert al.find_summaries(res, {"TW": "just_closed"}, state) == ["TW"]
    assert al.find_summaries(res, {"TW": "just_closed"}, state) == []
    msg = al.build_summary_message("TW", res, {}, 5, "https://example.github.io/x/")
    assert "被動元件" in msg


def test_weak_theme_no_alert():
    cfg, closes = _setup(1.0)
    res = compute(cfg, closes)
    assert al.find_intraday_alerts(res, {"TW": "open"}, {}, cfg.settings) == []


def test_missing_ticker_reported():
    cfg, closes = _setup(1.0)
    missing = resolve(cfg.all_stocks(), closes)
    assert any("US:VSH" in m for m in missing)


def test_rss_parse_and_merge():
    xml = b"""<rss><channel>
    <item><title>MLCC prices rise - Reuters</title><link>https://a</link>
      <pubDate>Mon, 07 Dec 2026 01:00:00 GMT</pubDate><source url="x">Reuters</source></item>
    <item><title>MLCC prices rise - Reuters</title><link>https://b</link>
      <pubDate>Mon, 07 Dec 2026 00:00:00 GMT</pubDate><source url="x">Reuters</source></item>
    <item><title>old news</title><link>https://c</link>
      <pubDate>Mon, 01 Dec 2026 00:00:00 GMT</pubDate></item>
    </channel></rss>"""
    items = parse_rss(xml, "en")
    assert items[0]["title"] == "MLCC prices rise" and items[0]["source"] == "Reuters"
    zh = [{"title": "國巨大漲", "link": "https://z", "source": "鉅亨網", "lang": "zh",
           "published": "2026-12-06T23:00:00+00:00"}]
    out = merge(items + zh, 10, datetime(2026, 12, 7, 2, tzinfo=timezone.utc))
    titles = [x["title"] for x in out]
    assert titles == ["MLCC prices rise", "國巨大漲"]   # 去重、去舊


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
