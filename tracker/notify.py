"""發送通知：Telegram（推薦，免費無上限）或 LINE 官方帳號 Messaging API。

環境變數（在 GitHub 的 Settings → Secrets 設定）：
  TELEGRAM_BOT_TOKEN   必填（用 Telegram 的話）
  TELEGRAM_CHAT_ID     選填；沒填時會自動從「最近傳訊息給機器人的人」抓
  LINE_CHANNEL_TOKEN   選填（用 LINE 的話）
  LINE_USER_ID         選填（用 LINE 的話）
"""
from __future__ import annotations

import logging
import os
import re
from html import unescape

import requests

log = logging.getLogger(__name__)
TG_LIMIT = 3900
LINE_LIMIT = 4800


def _chunks(text: str, limit: int) -> list[str]:
    out, cur = [], ""
    for block in text.split("\n\n"):
        piece = block if not cur else cur + "\n\n" + block
        if len(piece) <= limit:
            cur = piece
        else:
            if cur:
                out.append(cur)
            cur = block[:limit]
    if cur:
        out.append(cur)
    return out


def telegram_chat_id(token: str, state: dict) -> str | None:
    cid = os.environ.get("TELEGRAM_CHAT_ID") or state.get("telegram_chat_id")
    if cid:
        return str(cid)
    try:
        r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15).json()
        for upd in reversed(r.get("result", [])):
            msg = upd.get("message") or upd.get("channel_post") or {}
            if msg.get("chat", {}).get("id"):
                cid = str(msg["chat"]["id"])
                state["telegram_chat_id"] = cid
                log.info("已自動找到 Telegram chat id")
                return cid
    except Exception as e:
        log.warning("查詢 Telegram chat id 失敗：%s", e)
    log.warning("找不到 Telegram chat id：請先在 Telegram 對你的機器人傳一句話（例如 hi），再重跑一次。")
    return None


def send_telegram(html: str, state: dict) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        return False
    cid = telegram_chat_id(token, state)
    if not cid:
        return False
    ok = True
    for part in _chunks(html, TG_LIMIT):
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=20, json={
                "chat_id": cid, "text": part, "parse_mode": "HTML",
                "disable_web_page_preview": True})
            if not r.ok:
                log.warning("Telegram 發送失敗：%s %s", r.status_code, r.text[:200])
                ok = False
        except requests.RequestException as e:
            log.warning("Telegram 連線失敗：%s", e)
            ok = False
    return ok


def html_to_text(html: str) -> str:
    text = re.sub(r'<a href="([^"]+)">([^<]+)</a>(（[^）\n]*）)?', r"\2\3\n\1", html)
    return unescape(re.sub(r"<[^>]+>", "", text))


def send_line(html: str) -> bool:
    token, uid = os.environ.get("LINE_CHANNEL_TOKEN"), os.environ.get("LINE_USER_ID")
    if not (token and uid):
        return False
    msgs = [{"type": "text", "text": p} for p in _chunks(html_to_text(html), LINE_LIMIT)][:5]
    try:
        r = requests.post("https://api.line.me/v2/bot/message/push", timeout=20,
                          headers={"Authorization": f"Bearer {token}"},
                          json={"to": uid, "messages": msgs})
        if not r.ok:
            log.warning("LINE 發送失敗：%s %s", r.status_code, r.text[:200])
        return r.ok
    except requests.RequestException as e:
        log.warning("LINE 連線失敗：%s", e)
        return False


def send(html: str, state: dict) -> bool:
    sent_tg = send_telegram(html, state)
    sent_line = send_line(html)
    if sent_tg:
        log.info("已發送到 Telegram")
    if sent_line:
        log.info("已發送到 LINE")
    if not (sent_tg or sent_line):
        log.warning("沒有設定任何通知管道，或發送失敗。訊息內容如下：\n%s", html_to_text(html))
    return sent_tg or sent_line
