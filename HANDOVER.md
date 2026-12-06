# 客戶交接清單

結案前逐項確認並勾選。

## 1. 帳號所有權
- [ ] GCP 專案由客戶的 Google 帳號／組織擁有（Owner 為客戶）
- [ ] LINE Developers Provider 與 Channel 由客戶帳號擁有（或已加客戶為 Admin）
- [ ] LINE Official Account 管理權限已移交
- [ ] 程式碼 repo 已移交或授權客戶存取

## 2. 帳單
- [ ] 帳單帳號為客戶本人付款方式，專案已連結
- [ ] 已設定預算與警示信（寄給客戶）
- [ ] 已向客戶說明成本項目（Cloud Run、Secret Manager、Cloud Build 等，費用未查證），並請其核對官方價格頁
- [ ] 確認 min-instances 仍為 0

## 3. Secret 輪替
- [ ] 交接時**重新產生** Channel access token（接案期間用過的視為已外洩風險）並更新 Secret Manager 新版本
- [ ] 必要時重設 Channel secret
- [ ] 更新後**必須重新部署**（secret 以環境變數掛載，`latest` 只在實例啟動時解析），並停用舊版本 secret
- [ ] 確認 repo 與聊天紀錄中沒有任何明文金鑰

輪替指令（用隱藏輸入，避免新值留在 shell 歷史）：`read -rsp 'new token: ' T && printf '%s' "$T" | gcloud secrets versions add LINE_CHANNEL_ACCESS_TOKEN --data-file=- --project <PROJECT_ID>; unset T`

## 4. 移交 IAM
- [ ] 客戶帳號具專案 Owner
- [ ] 移除接案者帳號的所有 IAM 角色（含 Cloud Run、Secret Manager、Cloud Build）
- [ ] 檢查沒有遺留的服務帳號金鑰（建議不建立金鑰）；執行身分為專用的 `linebot-run`，只有兩個 secret 的 secretAccessor
- [ ] 如需後續維護，另以最小權限（例如 Cloud Run Developer）個別授權並註明期限

## 5. 維護責任
- [ ] 書面約定：保固期、修正範圍、之後的維護是否另計
- [ ] 說明依賴更新（FastAPI、Python 基底映像）需定期處理
- [ ] 說明 LINE 平台／Google Cloud 政策變動可能需要調整
- [ ] 提供聯絡方式與回應時間
- [ ] 交付：README、本清單、部署指令、測試方式
