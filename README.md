# Cloud Run LINE webhook 範例

這個 repo 示範如何替需要接收 LINE webhook 的小型服務建立可測試、可部署的 FastAPI 基礎。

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
- 只處理文字事件，預設回傳相同文字；其他事件安全忽略。
- `LINE_REPLY_DISABLED=1` 可在本機或測試時停用外部回覆。
- 測試涵蓋簽章、健康檢查、事件篩選與例外處理（7 個 pytest，為自行撰寫，全程 mock）。

## 怎麼跑

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
LINE_CHANNEL_SECRET=local-secret LINE_REPLY_DISABLED=1 .venv/bin/python -m uvicorn app.main:app --port 8080
```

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
- 尚未實作 webhook 重送去重、事件時間戳檢查、佇列或持久化儲存。
- `handle_text` 目前只是 echo，產品需求需要自行擴充並加入對應測試。
- LINE 與雲端平台規則可能變動，未查證，上線前請核對。

## 授權

MIT，詳見 [`LICENSE`](LICENSE)。

## English

### Overview

This repository is a small FastAPI foundation for receiving LINE webhooks in a testable and deployable Cloud Run service.

### Demo

Run `python scripts/demo.py`. The demo uses fictional payload data only and never calls LINE or another external service. Captured output is in [`docs/demo-output.txt`](docs/demo-output.txt).

### Features

It provides a health endpoint, HMAC-SHA256 signature verification, text-event filtering, an echo handler, and a switch to disable external replies during local runs. The 7 pytest tests are self-written and fully mocked. They cover signature handling, event filtering, health checks, and handler failures.

### Running and deployment

Install development dependencies with `pip install -r requirements-dev.txt`, then run `pytest -q`. For local serving, set `LINE_CHANNEL_SECRET` and `LINE_REPLY_DISABLED=1` before starting Uvicorn. `deploy.sh` documents a Cloud Run source deployment; use `DRY_RUN=1` first and configure secrets (`LINE_CHANNEL_SECRET`, `LINE_CHANNEL_ACCESS_TOKEN`) and a dedicated service account in the customer project. These steps were not run or verified here. `HANDOVER.md` is a handover checklist template.

### Limits and unverified items

No real LINE API call, container build, Cloud Run deployment, or secret mount was verified here. Redelivery deduplication, timestamp checks, queues, and persistence are not implemented. Platform permissions, pricing, and policies are unverified; check the official documentation before going live.

### License

MIT. See [`LICENSE`](LICENSE).
