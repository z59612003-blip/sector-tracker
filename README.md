# 族群漲勢追蹤（美股・台股・日股・韓股）

每個交易日盤中每小時自動檢查各族群（衛星、被動元件、功率元件、太陽能、核能…共 24 個）的漲勢，
族群明顯走強就用 **Telegram** 通知你；每個市場收盤後再發一份「族群強弱排行」。
手機打開儀表板可以看全部族群排行、成分股漲幅，以及每個族群底下的中英日韓新聞。

全部免費：程式跑在 GitHub Actions，儀表板放在 GitHub Pages，股價來自 Yahoo Finance，
新聞來自 Google News（涵蓋鉅亨、經濟日報、Yahoo、Reuters、日經、韓經等）與 Seeking Alpha 的公開 RSS，**不需要任何網站帳號密碼**。

---

## 一次性設定（約 20 分鐘）

### 1. 建立 Telegram 機器人
1. 在 Telegram 搜尋 **@BotFather**，傳 `/newbot`
2. 依指示取名字（例如「族群雷達」）和帳號（要以 `bot` 結尾，例如 `huan_sector_bot`）
3. BotFather 會給你一串 **token**（長得像 `123456789:AAH...`）→ 先複製起來，**不要給別人**
4. 點 BotFather 給的連結打開你的機器人，按「開始」並傳一句 `hi`
5. 查自己的聊天 ID：在瀏覽器打開 `https://api.telegram.org/bot<你的token>/getUpdates`，找 `"chat":{"id":` 後面那串數字

### 2. 把 token 存到 GitHub
GitHub 這個專案頁面 → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**
- Name：`TELEGRAM_BOT_TOKEN`
- Secret：貼上剛剛的 token

再新增一個：
- Name：`TELEGRAM_CHAT_ID`
- Secret：第 1 步查到的聊天 ID（程式只會通知這個 ID，別人傳訊息給機器人也收不到通知）

### 3. 第一次執行（測試）
專案頁面 → **Actions** → 左邊點「族群漲勢追蹤」→ 右邊 **Run workflow** → 綠色 **Run workflow**
約 3 分鐘後 Telegram 會收到「✅ 設定成功」和目前各市場的族群排行。

> 如果沒收到：確認 `TELEGRAM_CHAT_ID` 填的是你自己的聊天 ID，再按一次 Run workflow。

### 4. 開啟儀表板網頁
**Settings** → **Pages** → Source 選 **Deploy from a branch** → Branch 選 **gh-pages**、資料夾 **/(root)** → Save
1–2 分鐘後儀表板網址就是：`https://你的GitHub帳號.github.io/sector-tracker/`
（手機瀏覽器打開後可以「加入主畫面」，用起來就像 App）

設定完成後就不用管了，之後週一到週五會自動執行。

---

## 什麼時候會通知

| 時間（台北） | 內容 |
|---|---|
| 台股 09:00–13:30、日韓 08:00–14:30 | 盤中每小時檢查：族群走強就通知 |
| 台股約 14:00、日韓約 15:00 | 收盤摘要：強勢前 5 名＋最弱 3 名＋最強族群的新聞 |
| 美股 22:30–05:00（夏令 21:30–04:00） | 盤中每小時檢查：族群走強就通知 |
| 美股收盤後約 05:00–06:00 | 美股收盤摘要 |

**盤中「強勢」的條件**（可在 `themes.yaml` 最上面調整）：
- 族群成分股今日平均漲幅 ≥ 3%
- 而且比大盤多漲 ≥ 2%
- 而且至少六成成分股上漲
- 同一天已通知過的族群，要再多漲 2% 才會再通知（避免一直吵）

註：GitHub 的排程偶爾會延遲 5–20 分鐘；股價約延遲 15–20 分鐘。

## 怎麼算族群漲勢
- 每個族群在各市場放一籃代表股，計算**等權平均**的今日／5 日／20 日漲幅
- 和大盤（標普500、加權指數、日經225、KOSPI）相比算出「超額報酬」
- 綜合強度 = 今日超額×50% ＋ 5 日超額×30% ＋ 20 日超額×20%，用來排名
- 顏色照台灣習慣：**紅漲綠跌**

## 新增／修改族群
直接在 GitHub 上編輯 `themes.yaml`（檔案右上角的鉛筆圖示），照著現有格式加就好：
```yaml
  - id: optics           # 英文代號，不可重複
    name: 光學鏡頭
    news:
      zh: 光學鏡頭 OR 大立光
      en: smartphone camera lens
    TW: [3008 大立光, 3406 玉晶光]
```
台股不用分上市上櫃、韓股不用分 KOSPI/KOSDAQ，程式會自己判斷。代號打錯會在儀表板最下方列出來。

## 也想用 LINE 收通知？
LINE Notify 已在 2025 年停止服務，現在要用 LINE 官方帳號的 Messaging API（免費方案每月推播則數有限）。
在 Secrets 加上 `LINE_CHANNEL_TOKEN` 和 `LINE_USER_ID` 就會同時發到 LINE。

## 本機測試（給會寫程式的人）
```bash
pip install -r requirements.txt
python -m tracker.main --demo --no-notify   # 模擬資料，不連網
python -m tracker.main --no-notify          # 真實資料，只印出訊息不發送
python tests/test_logic.py                  # 邏輯測試
```

> 本工具只提供資訊整理，不構成投資建議。
