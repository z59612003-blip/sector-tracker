"""抓各族群新聞：Google News（中英日韓，涵蓋鉅亨、經濟日報、Yahoo、Reuters、日經、韓經等）＋ Seeking Alpha。

全部用公開 RSS，不需要任何帳號。
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import requests

log = logging.getLogger(__name__)

UA = {"User-Agent": "Mozilla/5.0 (sector-tracker; RSS reader)"}
GNEWS = {
    "zh": "hl=zh-TW&gl=TW&ceid=TW:zh-Hant",
    "en": "hl=en-US&gl=US&ceid=US:en",
    "ja": "hl=ja&gl=JP&ceid=JP:ja",
    "ko": "hl=ko&gl=KR&ceid=KR:ko",
}
LANG_LABEL = {"zh": "中", "en": "英", "ja": "日", "ko": "韓"}
MAX_AGE = timedelta(days=3)
SA_TICKERS_PER_THEME = 3


def _get(url: str) -> bytes | None:
    try:
        r = requests.get(url, headers=UA, timeout=15)
        if r.status_code == 200:
            return r.content
        log.info("新聞來源回應 %s：%s", r.status_code, url[:90])
    except requests.RequestException as e:
        log.info("新聞來源連線失敗：%s（%s）", url[:90], e)
    return None


def parse_rss(xml: bytes, lang: str, default_source: str = "") -> list[dict]:
    items = []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return items
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        if not title or not link or not re.match(r"https?://", link, re.I):
            continue
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None and src_el.text else default_source
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3].strip()
        pub = None
        if it.findtext("pubDate"):
            try:
                pub = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc)
            except (TypeError, ValueError):
                pub = None
        items.append({"title": title, "link": link, "source": source, "lang": lang,
                      "published": pub.isoformat() if pub else None})
    return items


def google_news(query: str, lang: str) -> list[dict]:
    url = f"https://news.google.com/rss/search?q={quote_plus(query + ' when:2d')}&{GNEWS[lang]}"
    xml = _get(url)
    return parse_rss(xml, lang) if xml else []


def seeking_alpha(ticker: str) -> list[dict]:
    xml = _get(f"https://seekingalpha.com/api/sa/combined/{ticker}.xml")
    return parse_rss(xml, "en", "Seeking Alpha") if xml else []


def _norm(title: str) -> str:
    return re.sub(r"[\W_]+", "", title.lower())[:60]


def merge(items: list[dict], limit: int, now: datetime) -> list[dict]:
    """去重、去掉太舊的新聞，按語言輪流挑最新的，避免全部都是英文。"""
    seen, fresh = set(), []
    for it in sorted(items, key=lambda x: x["published"] or "", reverse=True):
        key = _norm(it["title"])
        if not key or key in seen:
            continue
        if it["published"] and now - datetime.fromisoformat(it["published"]) > MAX_AGE:
            continue
        seen.add(key)
        fresh.append(it)
    by_lang: dict[str, list] = {}
    for it in fresh:
        by_lang.setdefault(it["lang"], []).append(it)
    order = [l for l in ["zh", "en", "ja", "ko"] if l in by_lang]
    picked = []
    while len(picked) < limit and any(by_lang[l] for l in order):
        for l in order:
            if by_lang[l] and len(picked) < limit:
                picked.append(by_lang[l].pop(0))
    picked.sort(key=lambda x: x["published"] or "", reverse=True)
    return picked


def fetch_theme_news(theme, limit: int, now: datetime) -> list[dict]:
    jobs = [(google_news, (q, lang)) for lang, q in theme.news.items() if lang in GNEWS]
    for st in theme.stocks.get("US", [])[:SA_TICKERS_PER_THEME]:
        jobs.append((seeking_alpha, (st.code,)))
    items = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(lambda j: j[0](*j[1]), jobs):
            items.extend(res)
    return merge(items, limit, now)
