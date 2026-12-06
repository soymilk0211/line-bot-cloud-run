"""最小可用 LINE Messaging API webhook（FastAPI）。"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os

import httpx
from fastapi import FastAPI, Header, HTTPException, Request

log = logging.getLogger("linebot")
REPLY_URL = "https://api.line.me/v2/bot/message/reply"

app = FastAPI()


def verify_signature(body: bytes, signature: str | None, secret: str) -> bool:
    """HMAC-SHA256(body, channel secret) → base64，常數時間比對。"""
    if not signature or not secret:
        return False
    digest = hmac.new(secret.encode(), body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest), signature.encode())


# ---- 可擴充的 handler 區塊：新增指令/功能改這裡 ----
def handle_text(text: str) -> str:
    """輸入使用者文字，回傳要回覆的文字。預設 echo。"""
    # 範例：if text == "營業時間": return "週一至週五 9:00-18:00"
    return text


def reply(reply_token: str, text: str) -> None:
    if os.getenv("LINE_REPLY_DISABLED") == "1":  # 測試/本機：不呼叫 LINE
        log.info("reply disabled: %s", text)
        return
    token = os.environ["LINE_CHANNEL_ACCESS_TOKEN"]
    r = httpx.post(
        REPLY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={"replyToken": reply_token, "messages": [{"type": "text", "text": text[:5000]}]},
        timeout=10,
    )
    if r.status_code != 200:
        log.error("LINE reply failed: %s %s", r.status_code, r.text)
# ----------------------------------------------------


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/callback")
async def callback(request: Request, x_line_signature: str | None = Header(default=None)):
    body = await request.body()
    if not verify_signature(body, x_line_signature, os.getenv("LINE_CHANNEL_SECRET", "")):
        raise HTTPException(status_code=401, detail="invalid signature")
    try:
        events = json.loads(body).get("events", [])
    except ValueError:
        raise HTTPException(status_code=400, detail="bad json")
    for ev in events:
        msg = ev.get("message") or {}
        # 只處理文字訊息；其他事件(貼圖、follow 等)忽略但仍回 200
        if ev.get("type") == "message" and msg.get("type") == "text" and ev.get("replyToken"):
            try:
                # 同步的 httpx/AI 呼叫丟到 thread，避免卡住 event loop 讓其他請求逾時
                await asyncio.to_thread(lambda: reply(ev["replyToken"], handle_text(msg.get("text", ""))))
            except Exception:  # 單一事件失敗不應讓 LINE 重送整批
                log.exception("handle event failed")
    return {"ok": True}
