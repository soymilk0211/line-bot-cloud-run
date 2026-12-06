"""離線 demo：用虛構 webhook 資料打本機 app（TestClient），不連線任何外部服務。"""
import base64
import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

os.environ["LINE_CHANNEL_SECRET"] = "demo-secret"  # 虛構
os.environ["LINE_REPLY_DISABLED"] = "1"  # 不呼叫 LINE reply API
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

SECRET = "demo-secret"


def sign(body: bytes) -> str:
    return base64.b64encode(hmac.new(SECRET.encode(), body, hashlib.sha256).digest()).decode()


def send(label: str, payload, signature="auto"):
    body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
    sig = sign(body) if signature == "auto" else signature
    headers = {"Content-Type": "application/json"}
    if sig is not None:
        headers["X-Line-Signature"] = sig
    r = client.post("/callback", content=body, headers=headers)
    print(f"{label:<28} -> HTTP {r.status_code} {r.json()}")


def text_event(text):
    return {"events": [{"type": "message", "replyToken": "fake-token",
                        "message": {"type": "text", "text": text}}]}


client = TestClient(app)
print("offline demo (fictional data, no network)")
print(f"GET /healthz                 -> {client.get('/healthz').json()}")
send("valid signature, text", text_event("你好，展示用資料"))
send("valid signature, sticker", {"events": [{"type": "message", "replyToken": "t",
                                              "message": {"type": "sticker"}}]})
send("wrong signature", text_event("hi"), signature="AAAA")
send("missing signature", text_event("hi"), signature=None)
send("valid signature, bad JSON", b"not-json")
