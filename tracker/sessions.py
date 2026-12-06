"""判斷各市場現在是盤中、剛收盤還是休市（以當地時間計）。"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

SESSIONS = {
    # market: (時區, 開盤, 收盤)
    "US": ("America/New_York", time(9, 30), time(16, 0)),
    "TW": ("Asia/Taipei", time(9, 0), time(13, 30)),
    "JP": ("Asia/Tokyo", time(9, 0), time(15, 30)),
    "KR": ("Asia/Seoul", time(9, 0), time(15, 30)),
}

# 收盤後多久內仍算「剛收盤」（GitHub 排程可能延遲，所以給寬一點）
CLOSE_WINDOW = timedelta(hours=4)


def local_now(market: str, now_utc: datetime) -> datetime:
    return now_utc.astimezone(ZoneInfo(SESSIONS[market][0]))


def status(market: str, now_utc: datetime, as_of: str | None) -> str:
    """回傳 open / just_closed / closed。

    as_of 是股價資料的最新交易日；若不是當地今天，代表今天休市（假日或颱風假）。
    """
    tz, open_t, close_t = SESSIONS[market]
    now = local_now(market, now_utc)
    if now.weekday() >= 5:
        return "closed"
    if as_of != now.date().isoformat():
        return "closed"
    open_dt = now.replace(hour=open_t.hour, minute=open_t.minute, second=0, microsecond=0)
    close_dt = now.replace(hour=close_t.hour, minute=close_t.minute, second=0, microsecond=0)
    if open_dt <= now < close_dt:
        return "open"
    if close_dt <= now < close_dt + CLOSE_WINDOW:
        return "just_closed"
    return "closed"
