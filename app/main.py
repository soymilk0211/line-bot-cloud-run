"""最小可用 LINE Messaging API webhook（FastAPI）。"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import time
from collections import OrderedDict

import httpx
from fastapi import FastAPI, Header, HTTPException, Request

from app import i18n, llm

log = logging.getLogger("linebot")
REPLY_URL = "https://api.line.me/v2/bot/message/reply"

# 只有 /callback 與 /healthz；關閉自動產生的 /docs、/redoc、/openapi.json
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

MAX_BODY_BYTES = 1_000_000  # LINE webhook 通常遠小於此；驗簽前先限制，避免被灌記憶體
MAX_EVENTS = 100  # 單次請求最多處理的事件數
_seen: OrderedDict[str, None] = OrderedDict()  # 已處理的 webhookEventId（shortcut: 單實例記憶體，多實例請改共用儲存）
_SEEN_MAX = 10_000
_ID_MAX = 64  # LINE 的 userId／事件 ID 都遠短於此；過長視為異常，不進記憶體表
MAX_TEXT_CHARS = 500  # 單則文字處理上限（LINE 單則本身上限 5000 字），避免超長輸入吃 CPU


def _max_event_age() -> int:
    """事件時間戳容許的最大落差（秒）；0＝不檢查。非整數則用預設 600。"""
    try:
        return max(0, int(os.getenv("EVENT_MAX_AGE_SEC", "600")))
    except ValueError:
        return 600


def verify_signature(body: bytes, signature: str | None, secret: str) -> bool:
    """HMAC-SHA256(body, channel secret) → base64，常數時間比對。"""
    if not signature or not secret:
        return False
    digest = hmac.new(secret.encode(), body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest), signature.encode())


# ---- 可擴充的 handler 區塊：新增指令/功能改這裡 ----
# 新增功能 3 步：① locales/*.json 加 alias.<意圖> 與回覆文案 ② 這裡的 RESPONSES 加一行
# ③ llm.INTENTS 加進白名單（若要讓模型備援也能分類到它）
RESPONSES = {"help": "help", "hours": "hours"}  # 意圖 → 語言檔 key


def handle_text(text: str, user_id: str | None = None) -> dict:
    """輸入使用者文字，回傳要回覆的 LINE 訊息物件（含 Quick Reply）。"""
    text = text[:MAX_TEXT_CHARS]
    intent = i18n.match_intent(text)  # 先走規則
    llm_lang = None
    if intent is None and (guess := llm.classify(text, user_id)):  # 規則失敗才問模型
        intent, llm_lang = guess
    lang = i18n.resolve_lang(user_id, text, intent)
    if llm_lang and i18n.detect_lang(text) is None and i18n.auto_detect_enabled():
        lang = llm_lang
    if intent and intent.startswith("lang_"):
        key = "lang_set"
    else:
        key = RESPONSES.get(intent or "")
    if key is None:  # 聽不懂（含模型回 unknown/失敗）：雙語提示，不顯示模型任何文字
        body = f"{i18n.t('unknown', 'zh_TW')}\n{i18n.t('unknown', 'en')}"
    else:
        body = i18n.t(key, lang)
    return {"type": "text", "text": body, "quickReply": i18n.quick_reply(lang)}


def reply(reply_token: str, message: dict) -> None:
    if os.getenv("LINE_REPLY_DISABLED") == "1":  # 測試/本機：不呼叫 LINE
        log.info("reply disabled: %r", message["text"])  # %r：避免換行偽造日誌
        return
    token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
    if not token:
        log.error("缺少 LINE_CHANNEL_ACCESS_TOKEN，無法回覆。請設定該環境變數（Secret Manager 或 .env）；本機測試可設 LINE_REPLY_DISABLED=1。")
        return
    r = httpx.post(
        REPLY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"replyToken": reply_token, "messages": [{**message, "text": message["text"][:5000]}]},
        timeout=10,
    )
    if r.status_code != 200:
        log.error("LINE reply failed: %s %s", r.status_code, r.text[:200])
# ----------------------------------------------------


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/callback")
async def callback(request: Request, x_line_signature: str | None = Header(default=None)):
    try:
        if int(request.headers.get("content-length") or 0) > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="payload too large")
    except ValueError:
        raise HTTPException(status_code=400, detail="bad content-length")
    body = b""
    async for chunk in request.stream():  # 沒有 Content-Length（chunked）時也要限制
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="payload too large")
    if not os.getenv("LINE_CHANNEL_SECRET"):
        log.error("缺少 LINE_CHANNEL_SECRET，所有請求都會被拒絕。請設定該環境變數後重啟。")
    if not verify_signature(body, x_line_signature, os.getenv("LINE_CHANNEL_SECRET", "")):
        raise HTTPException(status_code=401, detail="invalid signature")
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):  # 深層巢狀 JSON 會丟 RecursionError
        raise HTTPException(status_code=400, detail="bad json")
    events = payload.get("events", []) if isinstance(payload, dict) else None
    if not isinstance(events, list):
        raise HTTPException(status_code=400, detail="bad payload")
    if len(events) > MAX_EVENTS:
        raise HTTPException(status_code=400, detail="too many events")
    max_age = _max_event_age()
    now_ms = time.time() * 1000
    for ev in events:
        if not isinstance(ev, dict):
            continue
        ts = ev.get("timestamp")
        if max_age and isinstance(ts, int) and not isinstance(ts, bool) and now_ms - ts > max_age * 1000:
            log.warning("忽略過舊事件（超過 %s 秒），疑似重放", max_age)
            continue
        eid = ev.get("webhookEventId")
        eid = eid if isinstance(eid, str) and len(eid) <= _ID_MAX else None
        if eid in _seen:  # LINE 重送同一事件：不重複處理
            continue
        msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
        # 只處理文字訊息；其他事件(貼圖、follow 等)忽略但仍回 200
        if ev.get("type") == "message" and msg.get("type") == "text" and ev.get("replyToken"):
            if eid:  # 先標記「處理中」，並發的同一事件才不會全數通過；失敗再移除
                _seen[eid] = None
                if len(_seen) > _SEEN_MAX:
                    _seen.popitem(last=False)
            try:
                # 同步的 httpx/AI 呼叫丟到 thread，避免卡住 event loop 讓其他請求逾時
                src = ev.get("source")
                uid = src.get("userId") if isinstance(src, dict) else None
                uid = uid if isinstance(uid, str) and len(uid) <= _ID_MAX else None
                await asyncio.to_thread(lambda: reply(ev["replyToken"], handle_text(str(msg.get("text", "")), uid)))
            except Exception:  # 單一事件失敗不應讓 LINE 重送整批
                _seen.pop(eid, None)
                log.exception("handle event failed")
    return {"ok": True}
