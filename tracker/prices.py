"""從 Yahoo Finance（yfinance）抓日線收盤價。盤中執行時，今天那根 K 棒就是即時（約延遲 15–20 分）價格。"""
from __future__ import annotations

import logging

import pandas as pd

log = logging.getLogger(__name__)

CHUNK = 80


def _normalize(series: pd.Series) -> pd.Series:
    s = series.dropna()
    s = s[s > 0]
    idx = pd.to_datetime(s.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    return s[~s.index.duplicated(keep="last")].sort_index()


def download_closes(symbols: list[str], period: str = "3mo", threads: bool = True) -> dict[str, pd.Series]:
    """回傳 {Yahoo代號: 收盤價序列}，抓不到的代號不會出現在結果中。"""
    import yfinance as yf

    # 台股/韓股會同時試 .TW/.TWO、.KS/.KQ，其中一個一定抓不到，關掉這些預期中的錯誤訊息
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)

    out: dict[str, pd.Series] = {}
    symbols = sorted(set(symbols))
    for i in range(0, len(symbols), CHUNK):
        chunk = symbols[i:i + CHUNK]
        try:
            df = yf.download(chunk, period=period, interval="1d", group_by="ticker",
                             auto_adjust=True, threads=threads, progress=False)
        except Exception as e:  # 網路錯誤時整批略過
            log.warning("下載股價失敗 %s...: %s", chunk[:3], e)
            continue
        if df is None or df.empty:
            continue
        for sym in chunk:
            try:
                if isinstance(df.columns, pd.MultiIndex):
                    if sym not in df.columns.get_level_values(0):
                        continue
                    col = df[sym]["Close"]
                else:
                    col = df["Close"]
                s = _normalize(col)
                if len(s) >= 2:
                    out[sym] = s
            except Exception as e:
                log.debug("解析 %s 失敗: %s", sym, e)
    return out


def resolve(stocks, closes: dict[str, pd.Series]) -> list[str]:
    """替每支股票挑出有資料的 Yahoo 代號（例如 .TW 或 .TWO），回傳找不到資料的股票清單。"""
    missing = []
    for st in stocks:
        best = None
        for cand in st.candidates:
            s = closes.get(cand)
            if s is None:
                continue
            if best is None or s.index[-1] > closes[best].index[-1]:
                best = cand
        st.symbol = best
        if best is None:
            missing.append(f"{st.market}:{st.code} {st.name}")
    return sorted(set(missing))
