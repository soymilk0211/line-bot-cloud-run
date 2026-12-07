# Cloud Run LINE webhook 範例

這個 repo 示範如何替需要接收 LINE webhook 的小型服務建立可測試的 FastAPI 基礎，並附 Cloud Run 部署腳本（部署腳本未實測）。

## Demo

Demo 只使用虛構的 webhook payload，不會連線到 LINE 或其他外部服務：

```bash
python scripts/demo.py
```

所有資料皆為虛構。執行輸出（存於 [`docs/demo-output.txt`](docs/demo-output.txt)）：

```text
offline demo (fictional data, no network)
GET /healthz                 -> {'status': 'ok'}
valid signature, text        -> HTTP 200 {'ok': True}
valid signature, sticker     -> HTTP 200 {'ok': True}
wrong signature              -> HTTP 401 {'detail': 'invalid signature'}
missing signature            -> HTTP 401 {'detail': 'invalid signature'}
valid signature, bad JSON    -> HTTP 400 {'detail': 'bad json'}
```

## 功能

- `GET /healthz` 健康檢查。
- `POST /callback` 以 HMAC-SHA256 驗證 `X-Line-Signature`。
- 只處理文字事件；其他事件安全忽略。
- 中英雙語：認得中英文指令、依使用者語言回覆、看不懂時給雙語提示與快速回覆按鈕（見下方）。
- `LINE_REPLY_DISABLED=1` 可在本機或測試時停用外部回覆。
- 測試涵蓋簽章、健康檢查、事件篩選、例外處理、異常 payload、雙語與語言模型備援（112 個 pytest，為自行撰寫，全程 mock）。

## 雙語支援

```text
客人：Hours?                         客人：營業時間
Bot ：We're open Mon–Fri,            Bot ：營業時間：週一至週五 9:00–18:00，
      9 AM–6 PM, and closed on             週末公休。
      weekends.                      客人：asdf
客人：中文                           Bot ：不好意思，我沒看懂，請點下方按鈕試試。
Bot ：好的，之後用中文回覆你。             Sorry, I didn't catch that. Try one of the buttons below.
```

- **指令**：整句比對，不分大小寫、容忍前後空白與結尾標點（`HOURS`、`Opening  Hours?`、`營業時間？`）；一般聊天句子（如 `what are your hours on sunday`）不會被誤判。
- **回覆語言**：訊息含中文字→中文，純英文→英文；emoji／數字沿用上次的語言。每位使用者的偏好會被記住，輸入 `English`／`中文` 可明確切換。
- **固定單一語言**：`AUTO_DETECT_LANG=false` 並以 `DEFAULT_LANG` 指定語言，此時不偵測、不開放切換。
- **新增指令或文案**：改 `app/locales/zh_TW.json` 與 `en.json`（key 必須一致，測試會檢查），並在 `app/main.py` 的 `RESPONSES` 加一行。
- **新增語言**：複製 `en.json` 成 `<代碼>.json`、翻譯，再把代碼加進 `app/i18n.py` 的 `LANGS`。缺 key 時自動退回 `DEFAULT_LANG`，不會報錯。
- 金額、時間格式寫在各語言檔的文案裡（例如中文 `NT$1,200`、英文 `NT$1,200` 或 `TWD 1,200`；`18:00` 對 `6 PM`），請同一語言內保持一致。

### 聽不懂才問語言模型（預設關閉）

預設不會呼叫任何模型。要開啟，在 `.env`（或 Secret Manager）設定 `LLM_FALLBACK_ENABLED=true`，並填入**你自己**的 OpenAI 相容端點與金鑰（`LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY`，費用由你的帳號負擔）。`deploy.sh` 只掛載 LINE 的兩個密鑰；部署後要啟用備援，請先把 `LLM_API_KEY` 存進 Secret Manager，再用 `--set-secrets` 加進服務（此步驟未實測）。

- 只有規則比對失敗時才呼叫；模型只回傳 `{"intent": …, "lang": …}`，意圖限白名單（`help`／`hours`／`unknown`），結果交回原本的流程處理。
- 模型不會直接回覆客人，也不能報價或執行白名單以外的動作；逾時、出錯、輸出不合法時，一律退回雙語提示。
- 防護：輸入截斷（`LLM_MAX_INPUT_CHARS`）、請求逾時（`LLM_TIMEOUT`）、每人每分鐘限流（`LLM_RATE_PER_MIN`）、客人文字只當 JSON 資料送出、log 不記對話與金鑰。
- 全部以假的 provider 測試；沒有打過任何真實模型端點。

## 快速開始

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q                      # 112 passed
cp .env.example .env                               # 填入 LINE Developers 的值；只想本機試跑可把 LINE_REPLY_DISABLED 改成 1
set -a; . ./.env; set +a                           # 載入 .env
.venv/bin/python -m uvicorn app.main:app --port 8080
curl localhost:8080/healthz                        # {"status":"ok"}
```

測試環境：Python 3.13、FastAPI 0.165、httpx 0.29（2026-12-07 於全新 venv 實跑）。

## 常見問題

- **`/callback` 一直回 401**：簽章不符。確認 `LINE_CHANNEL_SECRET` 是該 Messaging API channel 的 secret，且已設定（沒設定時 log 會提示）。
- **LINE 沒收到回覆、log 出現「缺少 LINE_CHANNEL_ACCESS_TOKEN」**：補上 channel access token；本機試跑可設 `LINE_REPLY_DISABLED=1`，回覆只印在 log。
- **LINE Developers 按 Verify 失敗**：確認網址以 `/callback` 結尾且服務可從外網連到。
- **回 400**：簽章正確但內容不是預期的 LINE webhook JSON（含 `events` 陣列的物件）。
- **改了回覆文字沒變**：改的是 `app/locales/*.json`，需重啟服務。

程式碼不含任何金鑰；正式環境請用 Secret Manager 或等效的祕密管理方式注入環境變數。

## 怎麼部署

`deploy.sh` 可用 Cloud Run source deployment 建立服務。先以 `DRY_RUN=1` 檢查指令，再由有權限的專案擁有者執行：

```bash
PROJECT_ID=你的專案 REGION=asia-east1 DRY_RUN=1 ./deploy.sh
PROJECT_ID=你的專案 REGION=asia-east1 ./deploy.sh
```

部署前需自行準備（指令細節以官方文件為準，本 repo 未實測）：

1. 在客戶擁有的 GCP 專案啟用 Cloud Run、Cloud Build、Secret Manager。
2. 建立兩個 secret：`LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`（值來自 LINE Developers，勿寫進程式或 repo）。
3. 建立專用執行服務帳號（預設名稱 `linebot-run`，可用 `RUN_SA` 覆寫），只授予這兩個 secret 的 secretAccessor。
4. 執行 `deploy.sh`（`--allow-unauthenticated` 是因為 LINE 伺服器需呼叫公開 URL，請求以簽章驗證保護）。

`HANDOVER.md` 為結案交接清單範本。完成後將 `/callback` URL 填入 LINE Developers webhook 設定。Cloud Run、LINE 與 Secret Manager 的實際權限、費用和平台規則未在本機查證，上線前請核對官方文件與客戶專案設定。

## 限制與沒驗證的地方

- Demo 與 pytest 都使用 mock／本機資料，沒有呼叫真實 LINE API。
- Docker image、Cloud Run 部署、Secret Manager 掛載與費用未在本機驗證。
- 回覆失敗（LINE API 非 200、逾時）只記 log、仍回 200：reply token 一次性且短時效，重送通常也無法補回覆；需要可靠投遞請改用 push 訊息＋佇列。
- 重送去重（`webhookEventId`）只存在單一實例的記憶體；多實例、重啟後無效。尚未實作事件時間戳檢查、佇列或持久化儲存。
- 目前只有「說明」「營業時間」兩個示範指令，產品需求需要自行擴充並加入對應測試。
- 語言偏好存在記憶體，重啟或多實例會遺失；未讀取 LINE profile 的 language（需額外 API 呼叫）。
- Quick Reply 的數量與字數上限、語言模型備援都未在真實 LINE／真實模型端點驗證，LINE 規格未查證，上線前請核對官方文件。
- LINE 與雲端平台規則可能變動，未查證，上線前請核對。

## 安全性

已實作並有自動化測試（`tests/test_security_*.py`，本機 TestClient 與假模型）：

- 簽章：缺少、空白、錯誤、超長、他人金鑰、內容被竄改、空 secret 皆回 401；先驗簽、再解析 JSON。
- 請求大小：body 超過 1 MB（含沒有 `Content-Length` 的分塊傳輸）在驗簽前回 413；單次事件超過 100 個回 400；深層巢狀 JSON 回 400 而非 500。
- 重送與重放：相同 `webhookEventId` 只處理一次（先標記再處理，並發的同一事件也只會處理一次；處理失敗會取消標記，可由 LINE 重送補處理）；事件 `timestamp` 比現在早超過 `EVENT_MAX_AGE_SEC`（預設 600 秒，0＝不檢查）會被忽略。去重表仍是單實例記憶體。
- 輸入長度：單則文字只處理前 500 字；`userId`、事件 ID 超過 64 字元不進記憶體表；LINE 回傳錯誤時日誌只記前 200 字。
- 資源上限：語言偏好與限流紀錄各上限 10 萬筆；語言模型備援除了每人限流，另有全站每分鐘上限 `LLM_GLOBAL_RATE_PER_MIN`（預設 60）。仍建議在 API 供應商端另設用量上限。
- 語言模型備援：輸出必須是嚴格 JSON 白名單，其餘一律退回雙語提示；客人文字只當 JSON 資料送出；回覆文字只取自語言檔。
- 資訊揭露：已關閉 `/docs`、`/redoc`、`/openapi.json`；錯誤回應與日誌不含 channel secret、access token、API 金鑰；本機測試模式的日誌以 `%r` 輸出，避免換行偽造。
- 部署上傳範圍：`.gcloudignore` 改為白名單（只上傳 `app/`、`Dockerfile`、`requirements.txt`）。此設定未實際跑 `gcloud` 驗證，部署前請先用 `DRY_RUN=1` 並確認實際上傳的檔案清單。

沒做或沒測：沒有應用層的慢速連線（slowloris）逾時，依賴 Cloud Run 前端逾時與並發設定（未實測）；沒有第三方滲透測試；沒有打真實 LINE／模型服務，也沒有實際部署；`requirements.txt` 未鎖定版本與 hash、基底映像未固定 digest（正式交付建議鎖版本並啟用依賴更新通知）；多實例下的重送去重與全站限流需改用共用儲存；`--allow-unauthenticated` 是 LINE webhook 的必要條件，簽章驗證是唯一關卡，請妥善保管 channel secret。

**Security (English).** Covered by automated tests (local TestClient and a fake LLM): signature rejection cases, a 1 MB body cap enforced before verification (including chunked uploads), event-count cap, stale-event window and mark-before-process dedup (also under concurrency), input-length caps, deep-nesting JSON handled as 400, in-memory per-instance webhook-event dedup, bounded in-memory state, per-user and global LLM rate limits, strict-JSON allowlist for LLM output, docs endpoints disabled, no secrets in responses or logs. Not done: no third-party penetration test, no real LINE/LLM calls, no real deployment, dependencies not pinned or hashed, and the `.gcloudignore` allowlist was not verified with `gcloud`.

## 授權

MIT，詳見 [`LICENSE`](LICENSE)。

## English

### Overview

This repository is a small FastAPI foundation for receiving LINE webhooks in a testable and deployable Cloud Run service.

### Demo

Run `python scripts/demo.py`. The demo uses fictional payload data only and never calls LINE or another external service. Captured output is in [`docs/demo-output.txt`](docs/demo-output.txt).

### Features

It provides a health endpoint, HMAC-SHA256 signature verification, text-event filtering, an echo handler, and a switch to disable external replies during local runs. The 72 pytest tests are self-written and fully mocked. They cover signature handling, event filtering, health checks, handler failures, bilingual behavior, and the LLM fallback.

### Bilingual support

Commands are matched as whole sentences, case-insensitively, ignoring surrounding spaces and trailing punctuation (`HOURS`, `Opening  Hours?`, `營業時間？`), so ordinary chat is not misread. Replies follow the user's language: Chinese characters → Chinese, Latin letters only → English, emoji/numbers keep the last language. The preference is remembered per user; send `English` or `中文` to switch. Set `AUTO_DETECT_LANG=false` plus `DEFAULT_LANG` to pin a single language. Copy lives in `app/locales/*.json` (a test checks the keys match); to add a language, copy `en.json`, translate it, and add the code to `LANGS` in `app/i18n.py`. Missing keys fall back to `DEFAULT_LANG`. Unrecognized input gets a one-line Chinese + English hint with Quick Reply buttons.

### LLM fallback for unrecognized input (off by default)

Set `LLM_FALLBACK_ENABLED=true` and your **own** OpenAI-compatible `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`; usage is billed to your account. The model is called only when keyword rules fail, and only classifies the message into a whitelist (`help`/`hours`/`unknown`) plus language as strict JSON. It never writes replies, quotes prices, or triggers other actions; timeouts, errors, or invalid output fall back to the bilingual hint. Input is truncated, requests time out, calls are rate-limited per user, and logs never contain conversation text or keys. Tested only with a fake provider; no real endpoint was called. Quick Reply limits in LINE's API are unverified here.

### Running and deployment

Install development dependencies with `pip install -r requirements-dev.txt`, then run `pytest -q` (verified on a fresh venv: Python 3.13, FastAPI 0.165, httpx 0.29). For local serving, set `LINE_CHANNEL_SECRET` and `LINE_REPLY_DISABLED=1` before starting Uvicorn. `deploy.sh` documents a Cloud Run source deployment; use `DRY_RUN=1` first and configure secrets (`LINE_CHANNEL_SECRET`, `LINE_CHANNEL_ACCESS_TOKEN`) and a dedicated service account in the customer project. These steps were not run or verified here. `HANDOVER.md` is a handover checklist template.

### Limits and unverified items

No real LINE API call, container build, Cloud Run deployment, or secret mount was verified here. Reply failures are logged only and the webhook still returns 200 (reply tokens are single-use). Redelivery deduplication is in-memory per instance only; timestamp checks, queues, and persistence are not implemented. Platform permissions, pricing, and policies are unverified; check the official documentation before going live.

### License

MIT. See [`LICENSE`](LICENSE).
