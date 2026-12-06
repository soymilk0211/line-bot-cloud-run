#!/usr/bin/env bash
# 部署到 Cloud Run（從原始碼）。DRY_RUN=1 只印指令不執行；預設需輸入 yes 確認。
# 用法：PROJECT_ID=my-proj REGION=asia-east1 ./deploy.sh
set -euo pipefail
cd "$(dirname "$0")"   # --source . 一律以腳本所在目錄為 build context

: "${PROJECT_ID:?請設定 PROJECT_ID}"
: "${REGION:?請設定 REGION（例如 asia-east1）}"
SERVICE="${SERVICE:-linebot}"
# 專用執行身分（建立方式見 README「怎麼部署」），不要用 Compute Engine 預設服務帳號
RUN_SA="${RUN_SA:-linebot-run@${PROJECT_ID}.iam.gserviceaccount.com}"

CMD=(gcloud run deploy "$SERVICE"
  --project "$PROJECT_ID" --region "$REGION"
  --source .
  --service-account "$RUN_SA"
  --allow-unauthenticated
  --min-instances 0 --max-instances 2
  --memory 256Mi --cpu 1 --timeout 30
  --set-secrets "LINE_CHANNEL_SECRET=LINE_CHANNEL_SECRET:latest,LINE_CHANNEL_ACCESS_TOKEN=LINE_CHANNEL_ACCESS_TOKEN:latest")

echo "將執行："; printf ' %q' "${CMD[@]}"; echo

if [ "${DRY_RUN:-0}" = "1" ]; then
  echo "[DRY_RUN] 未執行任何指令。"; exit 0
fi

read -r -p "專案 $PROJECT_ID / 區域 $REGION，確定部署？輸入 yes 繼續：" ans
[ "$ans" = "yes" ] || { echo "已取消。"; exit 1; }
"${CMD[@]}"
